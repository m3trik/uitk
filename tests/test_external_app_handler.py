# !/usr/bin/python
# coding=utf-8
"""Tests for ExternalAppHandler — mock-only, no real subprocess / network."""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

from conftest import setup_qt_application

setup_qt_application()

from uitk import Switchboard
from uitk.handlers.external_app_handler import ExternalAppHandler
from uitk.handlers._version_gate import _VersionGate


def _make_sb():
    return Switchboard(handlers={"external_app": ExternalAppHandler})


class TestExternalAppVisibilityTracking(unittest.TestCase):
    """In-process widget show/hide must fire entries-changed signals.

    Regression: without this wiring, the browser's row icon stayed on
    "Focus" forever once the user hid the external app's window —
    only the *live-queried* state (footer text, name-column gold-italic)
    updated, because the dataChanged-driven button refresh never fired.

    The handler installs a Show/Hide event filter on the in-process
    widget so the entry-changed signal fires regardless of *how* the
    widget gets hidden (its own header X, ALT+F4, programmatic hide).
    """

    def _set_up(self):
        from qtpy import QtWidgets
        import types

        sb = _make_sb()
        fake_mod = types.ModuleType("fake_external_app_visibility")
        fake_mod.FakeUI = type("FakeUI", (QtWidgets.QMainWindow,), {})
        sys.modules["fake_external_app_visibility"] = fake_mod
        return sb

    def test_event_filter_installed_on_show(self):
        sb = self._set_up()
        h = sb.handlers.external_app
        h.register(
            "vt",
            module="fake_external_app_visibility",
            entry="FakeUI",
            mode="in_process",
        )
        with patch.object(ExternalAppHandler, "_is_importable", return_value=True):
            widget = h.launch("vt")
        self.assertTrue(
            getattr(widget, "_uitk_external_visibility_wired", False),
            "_show_in_process must install the visibility event filter.",
        )

    def test_widget_hide_fires_entry_changed_signal(self):
        from qtpy import QtWidgets

        sb = self._set_up()
        h = sb.handlers.external_app
        h.register(
            "vt",
            module="fake_external_app_visibility",
            entry="FakeUI",
            mode="in_process",
        )
        received = []
        sb.on_handler_entry_changed.connect(lambda hn, en: received.append((hn, en)))
        with patch.object(ExternalAppHandler, "_is_importable", return_value=True):
            widget = h.launch("vt")
        # Show event fires on launch; clear baseline.
        QtWidgets.QApplication.processEvents()
        received.clear()
        widget.hide()
        QtWidgets.QApplication.processEvents()
        self.assertTrue(
            any(en == "vt" for _, en in received),
            f"widget.hide() must fire on_handler_entry_changed; received={received}",
        )

    def test_filter_is_idempotent(self):
        from qtpy import QtWidgets

        sb = self._set_up()
        h = sb.handlers.external_app
        h.register(
            "vt",
            module="fake_external_app_visibility",
            entry="FakeUI",
            mode="in_process",
        )
        with patch.object(ExternalAppHandler, "_is_importable", return_value=True):
            widget = h.launch("vt")
            # Re-launching should NOT install a second filter
            # (we'd double-fire the entry-changed signal otherwise).
            len(
                widget.findChildren(
                    QtWidgets.QApplication.instance().__class__.__mro__[1]
                    if False
                    else type(widget.parent() or widget)
                )
            )
            h.launch("vt")
        # The wiring flag prevents a second installEventFilter call —
        # the simplest assertion is that the flag stays set and a
        # repeat launch doesn't blow up.
        self.assertTrue(getattr(widget, "_uitk_external_visibility_wired"))


class TestExternalAppUserTags(unittest.TestCase):
    """User-edited tags on external apps persist via the handler's config.

    External tools have no XML backing file, so the .ui semantic of
    "file_tags = XML tags" doesn't apply directly. Instead, the handler
    stores user-curated tags in its ``SettingsManager`` config branch.
    This keeps the browser's inline tag editor working uniformly across
    file-backed and external entries (the user shouldn't have to know
    which is which).
    """

    def _fresh_sb(self):
        sb = _make_sb()
        # Wipe any leftover config from a prior test.
        sb.handlers.external_app.config.setValue("user_tags", {})
        return sb

    def test_save_tags_persists_to_config(self):
        sb = self._fresh_sb()
        h = sb.handlers.external_app
        h.register("mytool", module="mytool", entry="UI")
        h.save_tags("mytool", ["alpha", "beta"])
        self.assertEqual(
            h.config.value("user_tags", {}),
            {"mytool": ["alpha", "beta"]},
        )

    def test_save_tags_normalises_input(self):
        """Strips whitespace and empty entries; result is sorted."""
        sb = self._fresh_sb()
        h = sb.handlers.external_app
        h.register("mytool", module="mytool", entry="UI")
        h.save_tags("mytool", [" b ", "a", "", "  ", "a"])  # dupes + blanks
        self.assertEqual(
            h.config.value("user_tags", {})["mytool"],
            ["a", "b"],
        )

    def test_save_tags_empty_removes_entry(self):
        """Clearing all tags drops the tool from the persisted dict —
        no growing-empty-keys cruft over time."""
        sb = self._fresh_sb()
        h = sb.handlers.external_app
        h.register("mytool", module="mytool", entry="UI")
        h.save_tags("mytool", ["x"])
        h.save_tags("mytool", [])
        self.assertNotIn("mytool", h.config.value("user_tags", {}))

    def test_save_tags_strips_leading_hash(self):
        """Users type '#photogrammetry' (because the chips render with #).
        That prefix is display formatting only — the stored value must
        be plain 'photogrammetry'. Without this, the next render becomes
        '##photogrammetry' and the chip filter / context-menu items all
        get the doubled prefix."""
        sb = self._fresh_sb()
        h = sb.handlers.external_app
        h.register("mytool", module="mytool", entry="UI")
        h.save_tags("mytool", ["#photogrammetry", "##oldbug", "  #materials "])
        self.assertEqual(
            h.config.value("user_tags", {})["mytool"],
            ["materials", "oldbug", "photogrammetry"],
        )

    def test_user_tags_heal_pre_existing_hash_prefix_on_read(self):
        """Settings persisted before the strip fix may have leading '#'
        in stored values. ``_user_tags`` cleans on read so the bug
        doesn't keep re-rendering as '##tag'."""
        sb = self._fresh_sb()
        h = sb.handlers.external_app
        h.register("mytool", module="mytool", entry="UI")
        # Bypass save_tags' cleanup — write raw bad data straight to config.
        h.config.setValue(
            "user_tags",
            {"mytool": ["#photogrammetry", "##doublebug", "  #m  "]},
        )
        self.assertEqual(
            h._user_tags(),
            {"mytool": ["doublebug", "m", "photogrammetry"]},
        )

    def test_save_tags_unknown_tool_raises(self):
        sb = self._fresh_sb()
        with self.assertRaises(ValueError):
            sb.handlers.external_app.save_tags("ghost", ["x"])

    def test_entries_expose_user_tags_as_file_tags(self):
        """The browser's editable tag column reads from FileTagsRole.
        User-added tags must appear there (not in inherited_tags) so
        the inline editor's text matches what the user typed."""
        sb = self._fresh_sb()
        h = sb.handlers.external_app
        h.register("mytool", module="mytool", entry="UI", tags={"declared"})
        h.save_tags("mytool", ["user_added"])
        entry = next(e for e in h.entries() if e.name == "mytool")
        self.assertEqual(entry.inherited_tags, frozenset({"declared"}))
        self.assertEqual(entry.file_tags, frozenset({"user_added"}))
        self.assertTrue(
            entry.editable_tags,
            "External-tool rows must be inline-editable like .ui rows.",
        )


class TestExternalAppClose(unittest.TestCase):
    def test_close_hides_a_window_its_header_drag_pinned(self):
        """Dragging a window's header pins it, and a pinned MainWindow vetoes
        a bare ``hide()``: the browser's Close did nothing to an extapps
        window once its header had been dragged."""
        import types

        from qtpy import QtWidgets
        from uitk.widgets.header import Header
        from uitk.widgets.mainWindow import MainWindow

        sb = _make_sb()
        window = MainWindow("pinned_app", sb)
        self.addCleanup(window.deleteLater)
        central = QtWidgets.QWidget()
        header = Header(parent=central, config_buttons=["hide"])
        header.setObjectName("header")
        QtWidgets.QVBoxLayout(central).addWidget(header)  # laid out, as a .ui's
        window.setCentralWidget(central)
        module = types.ModuleType("fake_external_app_pinned")
        module.PinnedUI = lambda *args, **kwargs: window
        sys.modules[module.__name__] = module
        self.addCleanup(sys.modules.pop, module.__name__, None)
        h = sb.handlers.external_app
        h.register(
            "pinned_app", module=module.__name__, entry="PinnedUI", mode="in_process"
        )
        with patch.object(ExternalAppHandler, "_is_importable", return_value=True):
            h.launch("pinned_app")
        header.toggle_pin(from_drag=True)  # what the drag does
        self.assertTrue(window.pinned)

        h.close("pinned_app")
        self.assertFalse(window.isVisible())
        self.assertFalse(window.pinned)

    def test_close_hides_an_app_object_that_is_no_widget(self):
        """An in-process entry may hand back any object with a ``hide``."""

        class Controller:
            hidden = False

            def hide(self):
                self.hidden = True

        h = _make_sb().handlers.external_app
        controller = Controller()
        h._in_process_widgets["controller"] = controller
        h.close("controller")
        self.assertTrue(controller.hidden)


class TestExternalAppDescription(unittest.TestCase):
    """An app's description: the one it was registered with, else the first
    paragraph of its module's docstring, read without importing the module."""

    def test_a_registered_description_is_the_entrys(self):
        h = _make_sb().handlers.external_app
        h.register("mytool", module="mytool", entry="UI", description="Do it.")
        entry = next(e for e in h.entries() if e.name == "mytool")
        self.assertEqual(entry.description, "Do it.")

    def test_without_one_the_modules_docstring_summary_is_read_unimported(self):
        import pythontk as ptk

        tmp = ptk.TempArtifacts("uitk_test_app_description", policy="scoped")
        self.addCleanup(tmp.cleanup)
        folder = tmp.dir_path()
        with open(os.path.join(folder, "desc_probe_app.py"), "w") as handle:
            handle.write(
                '"""Do the probe app\'s\n   one thing.\n\nMore detail."""\n'
                'raise RuntimeError("imported")\n'  # the read must never import
            )
        sys.path.insert(0, folder)
        self.addCleanup(sys.path.remove, folder)
        h = _make_sb().handlers.external_app
        h.register("probe", module="desc_probe_app", entry="UI")
        entry = next(e for e in h.entries() if e.name == "probe")
        self.assertEqual(entry.description, "Do the probe app's one thing.")
        self.assertNotIn("desc_probe_app", sys.modules)

    def test_an_apps_parent_packages_are_not_imported_either(self):
        """``find_spec`` imports a dotted name's parents, and a provider's
        ``__init__`` may import every app it ships (extapps' does): the first
        browser populate in a host imported 62 modules to read docstrings."""
        import pythontk as ptk

        tmp = ptk.TempArtifacts("uitk_test_app_description", policy="scoped")
        self.addCleanup(tmp.cleanup)
        package = os.path.join(tmp.dir_path(), "desc_probe_pkg")
        os.makedirs(package)
        with open(os.path.join(package, "__init__.py"), "w") as handle:
            handle.write('raise RuntimeError("imported")\n')
        with open(os.path.join(package, "app.py"), "w") as handle:
            handle.write('"""Do the nested app\'s one thing."""\n')
        sys.path.insert(0, os.path.dirname(package))
        self.addCleanup(sys.path.remove, os.path.dirname(package))
        h = _make_sb().handlers.external_app
        h.register("nested", module="desc_probe_pkg.app", entry="UI")
        entry = next(e for e in h.entries() if e.name == "nested")
        self.assertEqual(entry.description, "Do the nested app's one thing.")
        self.assertNotIn("desc_probe_pkg", sys.modules)

    def test_a_namespace_folder_on_the_way_is_found_too(self):
        """A namespace package below the top level recalculates its path
        against its parent in ``sys.modules`` -- unimported, by design -- so
        walking it raised KeyError: a regular package, then a namespace
        folder; and two namespace folders."""
        import pythontk as ptk

        tmp = ptk.TempArtifacts("uitk_test_app_description", policy="scoped")
        self.addCleanup(tmp.cleanup)
        root = tmp.dir_path()
        files = {
            ("desc_regular_pkg", "__init__.py"): 'raise RuntimeError("imported")\n',
            ("desc_regular_pkg", "ns", "app.py"): '"""Do the regular one."""\n',
            ("desc_ns_top", "ns", "app.py"): '"""Do the namespace one."""\n',
        }
        for parts, text in files.items():
            path = os.path.join(root, *parts)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as handle:
                handle.write(text)
        sys.path.insert(0, root)
        self.addCleanup(sys.path.remove, root)
        h = _make_sb().handlers.external_app
        for name, module, expected in (
            ("regular", "desc_regular_pkg.ns.app", "Do the regular one."),
            ("namespaces", "desc_ns_top.ns.app", "Do the namespace one."),
        ):
            h.register(name, module=module, entry="UI")
            entry = next(e for e in h.entries() if e.name == name)
            self.assertEqual(entry.description, expected, module)
        self.assertNotIn("desc_regular_pkg", sys.modules)

    def test_a_package_only_the_import_system_can_place_is_found(self):
        """A package below the top level that is no folder on the parent's
        path -- one inside a zip, or one an editable install remaps
        (setuptools' ``package_dir``, found by a ``sys.meta_path`` finder)
        -- is found the way an import would find it, still unimported."""
        import gc
        import importlib.metadata
        import importlib.util
        import zipfile

        import pythontk as ptk

        tmp = ptk.TempArtifacts("uitk_test_app_description", policy="scoped")
        self.addCleanup(tmp.cleanup)

        def release_archive():
            # The handler's entry-point scan (importlib.metadata) caches a
            # FastPath per sys.path entry, and a zip entry's holds the archive
            # open for the process's life: the cleanup above then failed on
            # Windows (WinError 32). On 3.11 (3.11.0, 3.11.4 checked)
            # ``importlib.invalidate_caches`` never reaches this cache, and
            # the finder's own ``invalidate_caches`` lacks ``@classmethod``
            # (callable on an instance only). The FastPath sits in a cycle:
            # collect to close the zip.
            finder = importlib.metadata.MetadataPathFinder()
            invalidate = getattr(finder, "invalidate_caches", None)
            if invalidate is not None:
                invalidate()
            gc.collect()

        self.addCleanup(release_archive)  # LIFO: after sys.path, before tmp
        root = tmp.dir_path()
        archive = os.path.join(root, "desc_zip.zip")
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("desc_zip_pkg/__init__.py", 'raise RuntimeError("imported")\n')
            zf.writestr("desc_zip_pkg/sub/__init__.py", 'raise RuntimeError("x")\n')
            zf.writestr("desc_zip_pkg/sub/app.py", '"""Do the zipped one."""\n')
        remapped = os.path.join(root, "src", "elsewhere")
        os.makedirs(os.path.join(root, "desc_ed_pkg"))
        os.makedirs(remapped)
        for path, text in (
            (
                os.path.join(root, "desc_ed_pkg", "__init__.py"),
                'raise RuntimeError("i")\n',
            ),
            (os.path.join(remapped, "__init__.py"), 'raise RuntimeError("i")\n'),
            (os.path.join(remapped, "app.py"), '"""Do the remapped one."""\n'),
        ):
            with open(path, "w") as handle:
                handle.write(text)

        class _EditableFinder:  # what setuptools' editable install appends
            @staticmethod
            def find_spec(fullname, path=None, target=None):
                if fullname != "desc_ed_pkg.remapped":
                    return None
                return importlib.util.spec_from_file_location(
                    fullname,
                    os.path.join(remapped, "__init__.py"),
                    submodule_search_locations=[remapped],
                )

        sys.path[:0] = [archive, root]
        self.addCleanup(lambda: [sys.path.remove(p) for p in (archive, root)])
        sys.meta_path.append(_EditableFinder)
        self.addCleanup(sys.meta_path.remove, _EditableFinder)
        h = _make_sb().handlers.external_app
        for name, module, expected in (
            ("zipped", "desc_zip_pkg.sub.app", "Do the zipped one."),
            ("remapped", "desc_ed_pkg.remapped.app", "Do the remapped one."),
        ):
            h.register(name, module=module, entry="UI")
            entry = next(e for e in h.entries() if e.name == name)
            self.assertEqual(entry.description, expected, module)
        for name in ("desc_zip_pkg", "desc_ed_pkg"):
            self.assertNotIn(name, sys.modules)

    def test_an_unfindable_module_has_no_description(self):
        h = _make_sb().handlers.external_app
        h.register("ghost_tool", module="no_such_module_xyz", entry="UI")
        entry = next(e for e in h.entries() if e.name == "ghost_tool")
        self.assertEqual(entry.description, "")


class _FakeDist:
    """Stand-in for an ``EntryPoint.dist`` with just a ``.name``."""

    def __init__(self, name):
        self.name = name


class _FakeEP:
    """Minimal stand-in for ``importlib.metadata.EntryPoint`` — only the
    fields ``ExternalAppHandler.discover`` reads."""

    def __init__(self, name, module, attr, extras=(), dist=None, value=None):
        self.name = name
        self.module = module
        self.attr = attr
        self.extras = list(extras)
        self.value = value if value is not None else f"{module}:{attr}"
        if dist is not None:
            self.dist = _FakeDist(dist)


class TestExternalAppDiscovery(unittest.TestCase):
    """Entry-point discovery is the contract that lets tools self-describe.

    Without it, every host (tentacle, etc.) had to enumerate tools in
    code — and forgetting one meant the tool never appeared in the UI
    browser. These tests pin down the behavior the design now relies on.
    """

    def _patched_eps(self, inproc=(), subproc=()):
        def _fn(group=None):
            if group == "uitk.external_apps.in_process":
                return list(inproc)
            if group == "uitk.external_apps":
                return list(subproc)
            return []

        return patch("importlib.metadata.entry_points", side_effect=_fn)

    def test_auto_discovers_inproc_group_with_mode_set(self):
        eps = [
            _FakeEP(
                "metashape_workflow",
                "metashape_workflow",
                "MetashapeWorkflowUI",
                ["photogrammetry"],
            )
        ]
        with self._patched_eps(inproc=eps):
            sb = _make_sb()
        h = sb.handlers.external_app
        self.assertTrue(h.is_registered("metashape_workflow"))
        cfg = h._apps["metashape_workflow"]
        self.assertEqual(cfg["mode"], "in_process")
        self.assertEqual(cfg["module"], "metashape_workflow")
        self.assertEqual(cfg["entry"], "MetashapeWorkflowUI")
        self.assertEqual(cfg["tags"], frozenset({"photogrammetry"}))

    def test_auto_discovers_subprocess_group_with_default_mode(self):
        eps = [_FakeEP("widget_kit", "widget_kit", "MainUI", ["utility"])]
        with self._patched_eps(subproc=eps):
            sb = _make_sb()
        cfg = sb.handlers.external_app._apps["widget_kit"]
        self.assertEqual(cfg["mode"], "subprocess")
        self.assertEqual(cfg["tags"], frozenset({"utility"}))

    def test_auto_discover_can_be_disabled(self):
        """Hosts wiring their own discovery (or none) can opt out."""
        eps = [_FakeEP("noisy_tool", "noisy_tool", "UI")]
        with self._patched_eps(inproc=eps):
            sb = Switchboard()  # No handler yet
            h = ExternalAppHandler(switchboard=sb, auto_discover=False)
            sb.register_handler("external_app", h)
        self.assertFalse(h.is_registered("noisy_tool"))

    def test_manual_registration_overrides_discovered_mode(self):
        """A host that wants different launch mode for a discovered tool
        re-registers — the manual call wins."""
        eps = [_FakeEP("flexible_tool", "flexible_tool", "UI")]
        with self._patched_eps(subproc=eps):
            sb = _make_sb()
        h = sb.handlers.external_app
        self.assertEqual(h._apps["flexible_tool"]["mode"], "subprocess")
        h.register(
            "flexible_tool", module="flexible_tool", entry="UI", mode="in_process"
        )
        self.assertEqual(h._apps["flexible_tool"]["mode"], "in_process")

    def test_entries_surface_discovered_tools(self):
        """The whole point: discovered tools flow through the unified
        entry surface so the browser sees them without host edits."""
        eps = [
            _FakeEP("alpha", "alpha", "AlphaUI", ["x"]),
            _FakeEP("beta", "beta", "BetaUI", ["y"]),
        ]
        with self._patched_eps(inproc=eps):
            sb = _make_sb()
        names = {
            e.name for e in sb.iter_handler_entries() if e.kind.startswith("external")
        }
        self.assertEqual(names, {"alpha", "beta"})


class TestRenamedAppsStillResolve(unittest.TestCase):
    """An app renamed keeps answering to its former name: a desktop shortcut,
    ``python -m <pkg> <former>`` or a host's call by the old name opens the app
    now under the new one. The former name is declared in its own group
    (``uitk.external_apps.renamed``: ``former = "module:Class"`` of the app it
    became), read without importing anything, and never listed."""

    def _patched(self, inproc, renamed):
        def _fn(group=None):
            if group == "uitk.external_apps.in_process":
                return list(inproc)
            if group == ExternalAppHandler.RENAMED_GROUP:
                return list(renamed)
            return []

        return patch("importlib.metadata.entry_points", side_effect=_fn)

    def test_a_former_name_resolves_to_the_app_it_became(self):
        app = _FakeEP("unity_scripts", "extapps.unity_scripts.launcher", "UnityScriptsUI")
        former = _FakeEP("unity_workflow", "extapps.unity_scripts.launcher", "UnityScriptsUI")
        with self._patched([app], [former]):
            sb = _make_sb()
        h = sb.handlers.external_app
        self.assertEqual(h.resolve_name("unity_workflow"), "unity_scripts")
        self.assertEqual(h.resolve_name("unity_scripts"), "unity_scripts")
        self.assertEqual(h.resolve_name("nope"), "nope")
        self.assertTrue(h.is_registered("unity_workflow"))
        names = {e.name for e in sb.iter_handler_entries() if e.kind.startswith("external")}
        self.assertEqual(names, {"unity_scripts"}, "a former name is never listed")

    def test_a_former_name_of_no_installed_app_resolves_to_nothing_new(self):
        former = _FakeEP("gone_workflow", "pkg.gone", "GoneUI")
        with self._patched([], [former]):
            sb = _make_sb()
        self.assertEqual(sb.handlers.external_app.resolve_name("gone_workflow"), "gone_workflow")


class TestDiscoveryDerivesInstallSpecAndGates(unittest.TestCase):
    """discover() should need zero host bookkeeping: the install spec comes
    from the entry point's distribution, and ``hide_<host>`` extras become
    visibility gates kept apart from semantic browser tags."""

    def _patched_eps(self, inproc=()):
        def _fn(group=None):
            return list(inproc) if group == "uitk.external_apps.in_process" else []

        return patch("importlib.metadata.entry_points", side_effect=_fn)

    def test_install_spec_derived_from_distribution(self):
        eps = [
            _FakeEP(
                "compositor",
                "extapps.texture_maps.compositor",
                "CompositorUI",
                dist="extapps",
            )
        ]
        with self._patched_eps(inproc=eps):
            sb = _make_sb()
        cfg = sb.handlers.external_app._apps["compositor"]
        self.assertEqual(cfg["install_spec"], "extapps")

    def test_hide_gate_partitioned_from_semantic_tags(self):
        eps = [
            _FakeEP(
                "substance",
                "extapps.substance_workflow",
                "SubUI",
                extras=["texturing", "hide_maya"],
                dist="extapps",
            )
        ]
        with self._patched_eps(inproc=eps):
            sb = _make_sb()
        cfg = sb.handlers.external_app._apps["substance"]
        # Semantic tag survives; the gate is stripped out of the tag set.
        self.assertEqual(cfg["tags"], frozenset({"texturing"}))
        self.assertEqual(cfg["hidden_in"], frozenset({"maya"}))


class TestExternalAppContextVisibility(unittest.TestCase):
    """entries() hides apps gated against the switchboard's context_tags —
    the same host-curation semantics widgets get via apply_visibility_policy,
    but driven by the dedicated ``hidden_in`` set so a semantic tag can
    never accidentally hide an app.

    Handlers are singletons keyed by ``id(switchboard)``; reuse can alias a
    fresh ``Switchboard()`` onto a cached handler. setUp resets the handler
    the sb is actually bound to and always mutates ``self.h.sb`` (which
    ``entries()`` reads), so the tests are isolation-safe.
    """

    def setUp(self):
        self.h = _make_sb().handlers.external_app
        self.h._apps.clear()
        self.h._providers.clear()
        self.h._bootstrapped.clear()

    def _context(self, tags):
        self.h.sb.context_tags = set(tags)

    def test_app_hidden_when_context_matches_gate(self):
        self._context({"maya"})
        self.h.register("compositor", module="m", entry="UI")  # no gate
        self.h.register("substance", module="m2", entry="UI2", hidden_in={"maya"})
        names = {e.name for e in self.h.entries()}
        self.assertIn("compositor", names)
        self.assertNotIn("substance", names)

    def test_gated_app_shown_in_other_context(self):
        self._context({"blender"})
        self.h.register("substance", module="m2", entry="UI2", hidden_in={"maya"})
        self.assertIn("substance", {e.name for e in self.h.entries()})

    def test_empty_context_lists_everything(self):
        self._context(set())
        self.h.register("substance", module="m2", entry="UI2", hidden_in={"maya"})
        self.assertIn("substance", {e.name for e in self.h.entries()})

    def test_gated_app_still_launchable_by_name(self):
        """Visibility filtering must not block a direct launch — the gate
        only governs *listing*, not reachability."""
        self._context({"maya"})
        self.h.register(
            "substance", module="m2", entry="UI2", hidden_in={"maya"}, mode="subprocess"
        )
        self.assertNotIn("substance", {e.name for e in self.h.entries()})
        with (
            patch.object(ExternalAppHandler, "_is_importable", return_value=True),
            patch.object(ExternalAppHandler, "_spawn", return_value=MagicMock()),
        ):
            self.assertIsNotNone(self.h.launch("substance"))


class TestProviderBootstrap(unittest.TestCase):
    """A provider package lets a host launch apps it never enumerated:
    on a miss the handler installs the provider, re-discovers, and retries —
    so no per-app module/entry list lives in host code.

    setUp resets the (singleton) handler so accumulated ``_apps`` /
    ``_bootstrapped`` from sibling tests can't leak in.
    """

    def setUp(self):
        self.h = _make_sb().handlers.external_app
        self.h._apps.clear()
        self.h._providers.clear()
        self.h._bootstrapped.clear()

    def test_provider_group_discovered_from_entry_points(self):
        prov = [_FakeEP("extapps", "extapps", None, value="extapps")]

        def _fn(group=None):
            return list(prov) if group == ExternalAppHandler.PROVIDER_GROUP else []

        with patch("importlib.metadata.entry_points", side_effect=_fn):
            sb = _make_sb()
        h = sb.handlers.external_app
        self.assertIn("extapps", h._providers)
        self.assertEqual(h._providers["extapps"]["probe_module"], "extapps")

    def test_unregistered_launch_installs_provider_then_launches(self):
        h = self.h
        h.add_provider("extapps", probe_module="extapps")

        def fake_discover(self_, groups=None):
            self_.register(
                "compositor",
                module="extapps.texture_maps.compositor",
                entry="CompositorUI",
                install_spec="extapps",
                mode="subprocess",
            )
            return 1

        def fake_importable(module, python):
            return module == "extapps.texture_maps.compositor"

        pm_instance = MagicMock()
        captured = {}

        def fake_spawn(**kw):
            captured.update(kw)
            return MagicMock()

        with (
            patch.object(ExternalAppHandler, "discover", fake_discover),
            patch.object(
                ExternalAppHandler, "_is_importable", side_effect=fake_importable
            ),
            patch("pythontk.PackageManager", return_value=pm_instance),
            patch.object(ExternalAppHandler, "_spawn", side_effect=fake_spawn),
        ):
            h.launch("compositor")

        pm_instance.install.assert_called_once_with("extapps")
        self.assertEqual(captured["module"], "extapps.texture_maps.compositor")

    def test_provider_attempted_only_once_per_session(self):
        h = self.h
        h.add_provider("extapps", probe_module="extapps")
        pm_instance = MagicMock()
        with (
            patch.object(ExternalAppHandler, "_is_importable", return_value=False),
            patch.object(ExternalAppHandler, "discover", lambda self_, groups=None: 0),
            patch("pythontk.PackageManager", return_value=pm_instance),
        ):
            with self.assertRaises(ValueError):
                h.launch("ghost")
            with self.assertRaises(ValueError):
                h.launch("ghost")  # provider already tried — no reinstall
        pm_instance.install.assert_called_once_with("extapps")

    def test_present_provider_is_not_reinstalled(self):
        """If the provider's probe module already imports, no install runs —
        bootstrap still re-discovers in case discovery was stale."""
        h = self.h
        h.add_provider("extapps", probe_module="extapps")
        pm_instance = MagicMock()

        def fake_discover(self_, groups=None):
            self_.register(
                "compositor", module="extapps.c", entry="UI", mode="subprocess"
            )
            return 1

        with (
            patch.object(ExternalAppHandler, "_is_importable", return_value=True),
            patch.object(ExternalAppHandler, "discover", fake_discover),
            patch("pythontk.PackageManager", return_value=pm_instance),
            patch.object(ExternalAppHandler, "_spawn", return_value=MagicMock()),
        ):
            # 'compositor' isn't registered yet; provider probe imports OK so
            # no install, but discover() during bootstrap surfaces it.
            h.launch("compositor")
        pm_instance.install.assert_not_called()


class TestExternalAppHandlerRegistry(unittest.TestCase):
    def test_handler_attached_to_switchboard(self):
        sb = _make_sb()
        self.assertIsInstance(sb.handlers.external_app, ExternalAppHandler)

    def test_singleton_key_does_not_collide_with_other_handlers(self):
        """Regression: SingletonMixin._instances is shared across subclasses,
        so two handlers using `singleton_key=id(switchboard)` would collide and
        the second registration would silently return the first handler's
        instance. ExternalAppHandler must scope its key by class."""
        from uitk.handlers.ui_handler import UiHandler

        sb = Switchboard(handlers={"ui": UiHandler, "external_app": ExternalAppHandler})
        self.assertIsInstance(sb.handlers.ui, UiHandler)
        self.assertIsInstance(sb.handlers.external_app, ExternalAppHandler)
        self.assertIsNot(sb.handlers.ui, sb.handlers.external_app)

    def test_register_stores_config(self):
        sb = _make_sb()
        sb.handlers.external_app.register(
            "mytool",
            module="mytool",
            entry="MyToolUI",
            install_spec="mytool==1.0",
        )
        self.assertTrue(sb.handlers.external_app.is_registered("mytool"))

    def test_launch_unknown_name_without_module_raises(self):
        sb = _make_sb()
        with self.assertRaises(ValueError):
            sb.handlers.external_app.launch("nonexistent")

    def test_the_unknown_name_error_names_the_places_it_looked(self):
        """The old message ("launch() requires a registered name or module=
        kwarg") described the signature rather than the situation.

        An app reaches the registry from a provider's installed metadata or,
        for a checkout on the path, from its pyproject. So a name that will
        not launch is a typo, a declaration missing from the entry-point
        table, or a package no one declared as a provider -- and the message
        has to name the last two, because neither raises anywhere else and
        both leave the app importing perfectly by hand. Listing what IS
        registered settles the typo, and an empty list points at the third.
        """
        sb = _make_sb()
        sb.handlers.external_app.register(
            "mytool", module="mytool.app", entry="MyToolUI"
        )
        with self.assertRaises(ValueError) as caught:
            sb.handlers.external_app.launch("mytoool")
        message = str(caught.exception)
        self.assertIn("mytoool", message)
        self.assertIn("mytool", message)  # what IS registered
        self.assertIn(ExternalAppHandler.IN_PROCESS_GROUP, message)
        self.assertIn(ExternalAppHandler.PROVIDER_GROUP, message)

    def test_launch_with_no_name_at_all_says_so(self):
        sb = _make_sb()
        with self.assertRaises(ValueError) as caught:
            sb.handlers.external_app.launch(None)
        # A different situation, so a different sentence: there is no name to
        # report as unregistered, and no entry-point table would have helped.
        self.assertNotIn(ExternalAppHandler.PROVIDER_GROUP, str(caught.exception))


class TestExternalAppHandlerLaunch(unittest.TestCase):
    def setUp(self):
        self.sb = _make_sb()
        self.handler = self.sb.handlers.external_app

    def test_importable_module_skips_install(self):
        """When module is importable, no install should run."""
        with (
            patch.object(
                ExternalAppHandler, "_is_importable", return_value=True
            ) as is_imp,
            patch("pythontk.PackageManager") as pm,
            patch.object(
                ExternalAppHandler, "_spawn", return_value=MagicMock()
            ) as spawn,
        ):
            self.handler.launch(module="anymod", entry="UI")
        is_imp.assert_called_once()
        pm.assert_not_called()
        spawn.assert_called_once()

    def test_missing_module_triggers_install(self):
        """When module is not importable but install_spec is set, install runs."""
        pm_instance = MagicMock()
        with (
            patch.object(
                ExternalAppHandler,
                "_is_importable",
                side_effect=[False, True],
            ),
            patch("pythontk.PackageManager", return_value=pm_instance),
            patch.object(
                ExternalAppHandler, "_spawn", return_value=MagicMock()
            ) as spawn,
        ):
            self.handler.launch(module="anymod", entry="UI", install_spec="anymod")
        pm_instance.install.assert_called_once_with("anymod")
        spawn.assert_called_once()

    def test_dcc_host_without_sibling_refuses_install(self):
        """A DCC host with no sibling python must raise, not hang.

        Regression: launch()'s direct install path had no host check (unlike
        _bootstrap_providers), so a launch needing a pip install would run it
        against maya.exe / blender.exe (the interpreter of an in-process launch
        inside a DCC) and HANG the host.

        Uses a path that does NOT exist on purpose: the sibling lookup is a
        filesystem probe, so pointing at a real install would make the result
        depend on whether the test machine has Maya (see the sibling test).
        """
        pm_instance = MagicMock()
        with (
            patch.object(ExternalAppHandler, "_is_importable", return_value=False),
            patch("pythontk.PackageManager", return_value=pm_instance),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                self.handler.launch(
                    module="somemod",
                    entry="UI",
                    install_spec="somemod",
                    python="C:/nonexistent-dcc/bin/maya.exe",
                    mode="subprocess",
                )
        pm_instance.install.assert_not_called()
        self.assertIn("host", str(ctx.exception).lower())

    def test_dcc_host_installs_through_its_sibling_python(self):
        """With a sibling present, install through IT rather than refusing.

        ``mayapy.exe`` shares Maya's site-packages, so a package installed
        there is importable by the running host — which is what the old
        refusal told the user to go do by hand. The host binary itself is
        still never pip'd (that is what would hang).
        """
        import shutil
        import tempfile
        from pathlib import Path

        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        bin_dir = os.path.join(tmp, "bin")
        os.makedirs(bin_dir)
        # Host-shaped, as ptk.AppLauncher.companion_python looks: maya.exe ->
        # mayapy.exe on Windows, Maya's maya.bin -> mayapy elsewhere.
        ext = ".exe" if sys.platform == "win32" else ""
        host = os.path.join(bin_dir, "maya.exe" if ext else "maya.bin")
        sibling = os.path.join(bin_dir, "mayapy" + ext)
        for f in (host, sibling):
            Path(f).write_text("")

        pm_instance = MagicMock()
        with (
            patch.object(ExternalAppHandler, "_is_importable", return_value=False),
            patch("pythontk.PackageManager", return_value=pm_instance) as pm_cls,
        ):
            with self.assertRaises(RuntimeError):
                # Still raises: _is_importable is stubbed False, so the
                # post-install check fails. The point is WHICH python was used.
                self.handler.launch(
                    module="somemod",
                    entry="UI",
                    install_spec="somemod",
                    python=host,
                    mode="subprocess",
                )
        pm_instance.install.assert_called_once_with("somemod")
        self.assertEqual(pm_cls.call_args.kwargs["python_path"], sibling)

    def test_non_dcc_interpreter_still_installs(self):
        """The guard must not block a normal standalone interpreter."""
        pm_instance = MagicMock()
        with (
            patch.object(
                ExternalAppHandler, "_is_importable", side_effect=[False, True]
            ),
            patch("pythontk.PackageManager", return_value=pm_instance),
            patch.object(ExternalAppHandler, "_spawn", return_value=MagicMock()),
        ):
            self.handler.launch(
                module="somemod",
                entry="UI",
                install_spec="somemod",
                python="C:/py/python.exe",
                mode="subprocess",
            )
        pm_instance.install.assert_called_once_with("somemod")

    def test_missing_module_without_install_spec_raises(self):
        with patch.object(ExternalAppHandler, "_is_importable", return_value=False):
            with self.assertRaises(RuntimeError):
                self.handler.launch(module="missingmod", entry="UI")

    def test_install_that_does_not_make_module_importable_raises(self):
        pm_instance = MagicMock()
        with (
            patch.object(ExternalAppHandler, "_is_importable", return_value=False),
            patch("pythontk.PackageManager", return_value=pm_instance),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                self.handler.launch(
                    module="brokenmod", entry="UI", install_spec="brokenmod"
                )
        self.assertIn("still not importable", str(ctx.exception))

    def test_kwargs_override_registered_values(self):
        self.handler.register(
            "tool",
            module="origmod",
            entry="OrigEntry",
            install_spec="origmod",
        )
        captured = {}

        def fake_spawn(**kw):
            captured.update(kw)
            return MagicMock()

        with (
            patch.object(ExternalAppHandler, "_is_importable", return_value=True),
            patch.object(ExternalAppHandler, "_spawn", side_effect=fake_spawn),
        ):
            self.handler.launch("tool", module="overridemod", entry="OverrideEntry")
        self.assertEqual(captured["module"], "overridemod")
        self.assertEqual(captured["entry"], "OverrideEntry")

    def test_launch_self_heals_stale_registration(self):
        """A cached registration whose entry-point module path changed on disk
        (package move / version bump) must self-heal: launch() re-discovers once
        and retries with the refreshed module instead of (re)installing."""
        self.handler.register(
            "tool",
            module="old.module",
            entry="UI",
            install_spec="pkg",
            mode="subprocess",
        )

        def fake_discover(self_, groups=None):
            # Simulate corrected on-disk metadata being picked up.
            self_._apps["tool"]["module"] = "new.module"
            return 1

        captured = {}

        def fake_spawn(**kw):
            captured.update(kw)
            return MagicMock()

        with (
            patch.object(
                ExternalAppHandler, "_is_importable", side_effect=[False, True]
            ),
            patch.object(ExternalAppHandler, "discover", fake_discover),
            patch("pythontk.PackageManager") as pm,
            patch.object(ExternalAppHandler, "_spawn", side_effect=fake_spawn),
        ):
            self.handler.launch("tool")

        pm.assert_not_called()  # re-discovery fixed it; no install needed
        self.assertEqual(captured["module"], "new.module")
        self.assertEqual(self.handler._apps["tool"]["module"], "new.module")

    def test_self_heal_falls_through_to_install_when_unchanged(self):
        """If re-discovery doesn't change the module (genuinely missing), the
        install fallback still runs and the original error still raises."""
        self.handler.register(
            "tool",
            module="missing.module",
            entry="UI",
            install_spec="pkg",
            mode="subprocess",
        )
        pm_instance = MagicMock()
        with (
            patch.object(ExternalAppHandler, "_is_importable", return_value=False),
            patch.object(ExternalAppHandler, "discover", lambda self_, groups=None: 0),
            patch("pythontk.PackageManager", return_value=pm_instance),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                self.handler.launch("tool")
        pm_instance.install.assert_called_once_with("pkg")
        self.assertIn("still not importable", str(ctx.exception))

    def test_self_heal_preserves_install_augmentation_fields(self):
        """Re-discovery during self-heal must not drop launch-augmentation
        fields (install_spec/python/show_kwargs) a manual register() layered on
        top of the entry point — discover() rebuilds from metadata alone."""
        # Entry point now advertises the corrected module path; the live
        # registration is the stale one plus a manually-added install_spec.
        eps = [_FakeEP("tool", "new.module", "UI")]
        self.handler.register(
            "tool",
            module="old.module",
            entry="UI",
            install_spec="pkg",
            mode="subprocess",
        )

        def fake_eps(group=None):
            return list(eps) if group == "uitk.external_apps.in_process" else []

        captured = {}

        def fake_spawn(**kw):
            captured.update(kw)
            return MagicMock()

        with (
            patch("importlib.metadata.entry_points", side_effect=fake_eps),
            patch.object(
                ExternalAppHandler,
                "_is_importable",
                side_effect=lambda m, p: m == "new.module",
            ),
            patch("pythontk.PackageManager") as pm,
            patch.object(ExternalAppHandler, "_spawn", side_effect=fake_spawn),
        ):
            # Discovery reads entry points through PackageManager's static
            # reader; the patch stands in for the installer, not for that.
            pm.entry_points.side_effect = lambda group: fake_eps(group=group)
            self.handler.launch("tool")

        pm.assert_not_called()
        self.assertEqual(captured["module"], "new.module")
        # install_spec survived the re-discovery (would be None if discover()'s
        # wholesale re-register had been left to clobber it).
        self.assertEqual(self.handler._apps["tool"]["install_spec"], "pkg")


class TestInProcessMode(unittest.TestCase):
    def setUp(self):
        self.sb = _make_sb()
        self.handler = self.sb.handlers.external_app

    def test_in_process_returns_widget_from_entry(self):
        """In in_process mode, launch() returns whatever entry() returns."""
        sentinel = object()
        fake_mod = MagicMock()
        fake_mod.FakeEntry = MagicMock(return_value=sentinel)
        with (
            patch.object(ExternalAppHandler, "_is_importable", return_value=True),
            patch("importlib.import_module", return_value=fake_mod) as import_mod,
        ):
            result = self.handler.launch(
                module="fakemod", entry="FakeEntry", mode="in_process"
            )
        import_mod.assert_called_once_with("fakemod")
        fake_mod.FakeEntry.assert_called_once_with()
        self.assertIs(result, sentinel)

    def test_in_process_without_entry_raises(self):
        """in_process mode has no `python -m` fallback — entry is required."""
        with patch.object(ExternalAppHandler, "_is_importable", return_value=True):
            with self.assertRaises(ValueError):
                self.handler.launch(module="fakemod", mode="in_process")

    def test_in_process_caches_widget_by_name(self):
        """Re-launching the same registered name returns the cached widget,
        so close-and-reopen via a button doesn't spawn duplicate windows."""
        self.handler.register("tool", module="m", entry="E", mode="in_process")

        first_widget = MagicMock()
        first_widget.objectName.return_value = "first"
        fake_mod = MagicMock()
        fake_mod.E = MagicMock(return_value=first_widget)

        with (
            patch.object(ExternalAppHandler, "_is_importable", return_value=True),
            patch("importlib.import_module", return_value=fake_mod),
        ):
            a = self.handler.launch("tool")
            b = self.handler.launch("tool")
        self.assertIs(a, b)
        # Entry was only called once — second launch hit the cache.
        fake_mod.E.assert_called_once()

    def test_in_process_recreates_when_widget_dead(self):
        """If the cached widget's C++ side has been deleted, launch() must
        create a fresh one instead of returning the dead wrapper."""
        self.handler.register("tool", module="m", entry="E", mode="in_process")

        dead_widget = MagicMock()
        dead_widget.objectName.side_effect = RuntimeError("deleted")
        new_widget = MagicMock()
        new_widget.objectName.return_value = "new"

        fake_mod = MagicMock()
        fake_mod.E = MagicMock(side_effect=[dead_widget, new_widget])

        with (
            patch.object(ExternalAppHandler, "_is_importable", return_value=True),
            patch("importlib.import_module", return_value=fake_mod),
        ):
            self.handler.launch("tool")
            result = self.handler.launch("tool")
        self.assertIs(result, new_widget)
        self.assertEqual(fake_mod.E.call_count, 2)

    def test_in_process_ad_hoc_call_does_not_cache(self):
        """Without a registered name, launch() can't key the cache —
        every call returns a fresh widget."""
        fake_mod = MagicMock()
        fake_mod.E = MagicMock(return_value=MagicMock())
        with (
            patch.object(ExternalAppHandler, "_is_importable", return_value=True),
            patch("importlib.import_module", return_value=fake_mod),
        ):
            self.handler.launch(module="m", entry="E", mode="in_process")
            self.handler.launch(module="m", entry="E", mode="in_process")
        self.assertEqual(fake_mod.E.call_count, 2)

    def test_in_process_install_uses_current_interpreter(self):
        """When module is missing in in_process mode, install runs against
        sys.executable (not _default_python which picks a standalone)."""
        pm_instance = MagicMock()
        fake_mod = MagicMock()
        fake_mod.E = MagicMock(return_value="ui")
        with (
            patch.object(
                ExternalAppHandler,
                "_is_importable",
                side_effect=[False, True],
            ),
            patch("pythontk.PackageManager", return_value=pm_instance) as pm_cls,
            patch("importlib.import_module", return_value=fake_mod),
        ):
            self.handler.launch(
                module="fakemod",
                entry="E",
                install_spec="fakemod",
                mode="in_process",
            )
        # PackageManager constructed against sys.executable, not a sibling
        pm_cls.assert_called_once_with(python_path=sys.executable)


class TestInProcessShowOptOut(unittest.TestCase):
    """``show=False`` returns the prepared widget without showing it.

    Hosts that want to route a freshly-launched in-process widget through
    a custom show path (e.g. the marking menu's cursor-relative
    positioning) need a way to get the widget back primed but invisible.
    Without this, ``launch()`` always called ``widget.show()`` and the
    custom show path either competed with it or had to hide-then-show
    (double flash).
    """

    def _set_up(self):
        from qtpy import QtWidgets
        import types

        sb = _make_sb()
        fake_mod = types.ModuleType("fake_external_app_show_optout")
        fake_mod.FakeUI = type("FakeUI", (QtWidgets.QMainWindow,), {})
        sys.modules["fake_external_app_show_optout"] = fake_mod
        return sb

    def test_show_false_does_not_show_widget(self):
        sb = self._set_up()
        h = sb.handlers.external_app
        h.register(
            "so",
            module="fake_external_app_show_optout",
            entry="FakeUI",
            mode="in_process",
        )
        with patch.object(ExternalAppHandler, "_is_importable", return_value=True):
            widget = h.launch("so", show=False)
        self.assertFalse(
            widget.isVisible(),
            "show=False must return a non-visible widget.",
        )

    def test_show_false_leaves_an_app_on_screen_where_it_is(self):
        """A host's own show may put the app under another window (the marking menu's: the DCC's), and
        asking for the app again took it from there, which hid it under the person's hand."""
        from qtpy import QtWidgets

        sb = self._set_up()
        h = sb.handlers.external_app
        h.register("so", module="fake_external_app_show_optout", entry="FakeUI", mode="in_process")
        host = QtWidgets.QMainWindow()
        self.addCleanup(host.deleteLater)
        with patch.object(ExternalAppHandler, "_is_importable", return_value=True), patch.object(
            sb, "parent", return_value=QtWidgets.QWidget()
        ):
            widget = h.launch("so", show=False)
            widget.setParent(host, widget.windowFlags())
            widget.show()
            self.assertIs(h.launch("so", show=False), widget)
        self.assertEqual((widget.isVisible(), widget.parent()), (True, host))

    def test_show_false_still_wires_visibility_filter(self):
        """Even without showing, the visibility forwarder must be
        installed so the eventual show (via marking_menu or otherwise)
        still drives the entries-changed signal."""
        sb = self._set_up()
        h = sb.handlers.external_app
        h.register(
            "so",
            module="fake_external_app_show_optout",
            entry="FakeUI",
            mode="in_process",
        )
        with patch.object(ExternalAppHandler, "_is_importable", return_value=True):
            widget = h.launch("so", show=False)
        self.assertTrue(
            getattr(widget, "_uitk_external_visibility_wired", False),
            "show=False must still install the visibility event filter.",
        )

    def test_show_default_true_shows_widget(self):
        """The default contract (show=True) is preserved."""
        sb = self._set_up()
        h = sb.handlers.external_app
        h.register(
            "so",
            module="fake_external_app_show_optout",
            entry="FakeUI",
            mode="in_process",
        )
        with patch.object(ExternalAppHandler, "_is_importable", return_value=True):
            widget = h.launch("so")
        self.assertTrue(widget.isVisible())


class TestInstallFailureSurfaces(unittest.TestCase):
    """PackageManager exceptions must propagate as RuntimeError.

    The original implementation let the underlying pip / install error
    bubble unchanged, which made it hard for hosts to catch ``RuntimeError``
    as the single "tool unavailable" signal. Wrap the failure so callers
    get a consistent exception type.
    """

    def test_pm_install_exception_becomes_runtime_error(self):
        sb = _make_sb()
        h = sb.handlers.external_app
        pm_instance = MagicMock()
        pm_instance.install.side_effect = OSError("network down")
        with (
            patch.object(ExternalAppHandler, "_is_importable", return_value=False),
            patch("pythontk.PackageManager", return_value=pm_instance),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                h.launch(module="missing", entry="UI", install_spec="missing")
        self.assertIn("Failed to install", str(ctx.exception))


class TestSpawnSnippet(unittest.TestCase):
    """Verify the subprocess invocation shape without running it."""

    def test_spawn_with_entry_uses_dash_c_snippet(self):
        with patch("pythontk.AppLauncher.launch") as launch:
            ExternalAppHandler._spawn(
                python=sys.executable,
                module="foo",
                entry="FooUI",
                show_kwargs={"pos": "screen", "app_exec": True},
            )
        call = launch.call_args
        args = call.kwargs.get("args") or call.args[1]
        self.assertEqual(args[0], "-c")
        snippet = args[1]
        self.assertIn("from foo import FooUI", snippet)
        self.assertIn("FooUI()", snippet)
        self.assertIn("pos='screen'", snippet)
        self.assertIn("app_exec=True", snippet)

    def test_a_non_ascii_show_kwarg_rides_the_command_line_as_ascii(self):
        """mayapy.exe (the python a Maya host resolves) decodes its command line
        in the ANSI code page as UTF-8: measured on Maya 2025, an accented letter
        arrived as a lone surrogate ("é" as "\\udce9") and each letter outside the
        code page as "?". The snippet spells values in ASCII escapes, which every
        interpreter reads back exactly."""
        title = "Zo\u00eb \u2605"
        with patch("pythontk.AppLauncher.launch") as launch:
            ExternalAppHandler._spawn(
                python=sys.executable,
                module="foo",
                entry="FooUI",
                show_kwargs={"title": title, "pos": "screen"},
            )
        call = launch.call_args
        snippet = (call.kwargs.get("args") or call.args[1])[1]
        self.assertTrue(snippet.isascii(), ascii(snippet))
        shown = snippet[snippet.index("ui.show(") + len("ui.show(") : -1]
        self.assertEqual(eval(f"dict({shown})"), {"title": title, "pos": "screen"})

    def test_a_non_ascii_show_kwarg_reaches_a_real_mayapy_ui_intact(self):
        import glob
        import json
        import shutil
        import subprocess

        programs = os.environ.get("ProgramFiles", r"C:\Program Files")
        found = sorted(
            glob.glob(
                os.path.join(programs, "Autodesk", "Maya20*", "bin", "mayapy.exe")
            )
        )
        if not found:
            self.skipTest("mayapy.exe not installed")
        here = os.path.dirname(os.path.abspath(__file__))
        where = os.path.join(here, "temp_tests", f"spawn {os.getpid()}")
        os.makedirs(where)
        self.addCleanup(shutil.rmtree, where, True)
        out = os.path.join(where, "shown.json")
        with open(os.path.join(where, "a5_probe_ui.py"), "w", encoding="utf-8") as fh:
            fh.write(
                "import json\n"
                "class ProbeUI:\n"
                "    def show(self, **kw):\n"
                f"        json.dump(kw, open({out!r}, 'w', encoding='utf-8'))\n"
            )
        title = "Zo\u00eb \u2605"

        def run(python, args=None, **kw):
            env = dict(os.environ, PYTHONPATH=where)
            return subprocess.run([python, *args], env=env, timeout=120)

        with patch("pythontk.AppLauncher.launch", side_effect=run):
            ExternalAppHandler._spawn(
                python=found[-1],
                module="a5_probe_ui",
                entry="ProbeUI",
                show_kwargs={"title": title},
            )
        with open(out, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), {"title": title})

    def test_spawn_without_entry_uses_dash_m(self):
        with patch("pythontk.AppLauncher.launch") as launch:
            ExternalAppHandler._spawn(
                python=sys.executable,
                module="foo",
                entry=None,
                show_kwargs=None,
            )
        call = launch.call_args
        args = call.kwargs.get("args") or call.args[1]
        self.assertEqual(args, ["-m", "foo"])


class TestLaunchCode(unittest.TestCase):
    """``launch_code`` routes through a FRESH handler, so what ``launch``
    provides -- installing a missing package, picking the interpreter, process
    isolation -- survives the copy; the registration is spelled out so the app
    launches whether or not its entry point is discoverable where it runs."""

    def _code(self, **register):
        sb = _make_sb()
        sb.handlers.external_app.register("mytool", **register)
        return sb.handlers.external_app.launch_code("mytool", theme="dark")

    def test_subprocess_app_spells_its_registration_and_runs_no_loop(self):
        code = self._code(
            module="mytool.app", entry="MyToolUI", install_spec="mytool==1.0"
        )
        compile(code, "<launch_code>", "exec")
        self.assertIn("from uitk import ExternalAppHandler", code)
        self.assertIn(
            "sb = Switchboard(handlers={'external_app': ExternalAppHandler})", code
        )
        for kwarg in (
            "module='mytool.app'",
            "entry='MyToolUI'",
            "install_spec='mytool==1.0'",
        ):
            self.assertIn(f"    {kwarg},", code)
        self.assertIn("sb.handlers.external_app.launch('mytool')", code)
        # The window lives in the child process: no loop here, and the style
        # options (theme=...) are not an external app's.
        self.assertNotIn("exec_", code)
        self.assertNotIn("theme", code)

    def test_in_process_app_runs_the_loop_only_when_it_owns_it(self):
        code = self._code(module="mytool.app", entry="MyToolUI", mode="in_process")
        self.assertIn("    mode='in_process',", code)
        self.assertIn("owns_loop = QtWidgets.QApplication.instance() is None", code)
        self.assertTrue(code.rstrip().endswith("sb.app.exec_()"))

    def test_unregistered_app_has_no_code(self):
        self.assertIsNone(_make_sb().handlers.external_app.launch_code("nope"))

    def test_fresh_interpreter_opens_an_in_process_app(self):
        from conftest import run_launch_snippet

        import pythontk as ptk

        with ptk.TempArtifacts("uitk_test_ext_launch_code", policy="scoped") as tmp:
            root = tmp.dir_path()
            with open(os.path.join(root, "uitk_ext_demo_app.py"), "w") as f:
                f.write(
                    "from qtpy import QtWidgets\n\n\n"
                    "class DemoUI(QtWidgets.QWidget):\n"
                    "    pass\n"
                )
            sys.path.insert(0, root)
            try:
                code = self._code(
                    module="uitk_ext_demo_app", entry="DemoUI", mode="in_process"
                )
            finally:
                sys.path.remove(root)
            result = run_launch_snippet(
                code,
                "[ns['sb'].handlers.external_app.is_visible('mytool'), "
                "len(exec_calls)]",
                extra_paths=[root],
            )
        self.assertEqual(result, [True, 1])


class TestDefaultPython(unittest.TestCase):
    """Regression: inside Maya, sys.executable is maya.exe — running
    `maya.exe -c "<python>"` invokes MEL, not Python. Default interpreter
    selection must skip DCC hosts and find a real Python."""

    def test_prefers_python_on_path(self):
        from uitk.handlers import external_app_handler as eth

        with (
            patch.object(eth.shutil, "which", return_value="/usr/bin/python"),
            patch.object(
                eth.ExternalAppHandler, "_externally_managed", return_value=False
            ),
        ):
            self.assertEqual(
                eth.ExternalAppHandler._default_python(), "/usr/bin/python"
            )

    @unittest.skipIf(os.name == "nt", "PEP 668 markers are a POSIX distro thing")
    def test_skips_a_path_python_that_forbids_pip(self):
        """Debian/Ubuntu's /usr/bin/python3 refuses pip (PEP 668) and ships no
        PySide6: an app installed into it could never launch. A venv's python
        -- a symlink to that same binary -- is judged by its OWN prefix."""
        import tempfile

        from uitk.handlers import external_app_handler as eth

        with tempfile.TemporaryDirectory() as root:
            distro = os.path.join(root, "usr", "bin", "python3")
            marker = os.path.join(
                root, "usr", "lib", "python3.12", "EXTERNALLY-MANAGED"
            )
            venv = os.path.join(root, "venv", "bin", "python3")
            for path in (distro, marker, venv):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                open(path, "w").close()
            self.assertTrue(eth.ExternalAppHandler._externally_managed(distro))
            self.assertFalse(eth.ExternalAppHandler._externally_managed(venv))
            with (
                patch.object(eth.shutil, "which", return_value=distro),
                patch.object(eth.sys, "executable", "/some/standalone/python"),
            ):
                self.assertEqual(
                    eth.ExternalAppHandler._default_python(), "/some/standalone/python"
                )

    def test_inside_blender_the_bundled_python_is_found_not_the_host(self):
        """Blender ships its interpreter under ``<ver>/python/bin``, not beside
        ``blender.exe``: a lookup beside the binary missed it and handed back
        the GUI binary, which runs ``-c`` as a second Blender, not Python."""
        import tempfile

        from uitk.handlers import external_app_handler as eth

        ext = ".exe" if os.name == "nt" else ""
        with tempfile.TemporaryDirectory() as root:
            host = os.path.join(root, "blender" + ext)
            prefix = os.path.join(root, "5.1", "python")
            bundled = os.path.join(prefix, "bin", "python" + ext)
            for path in (host, bundled):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                open(path, "w").close()
            with (
                patch.object(eth.shutil, "which", return_value=None),
                patch.object(eth.sys, "executable", host),
                patch.object(eth.sys, "prefix", prefix),
                patch.object(eth.sys, "base_prefix", prefix),
                patch.object(eth.sys, "exec_prefix", prefix),
            ):
                self.assertEqual(eth.ExternalAppHandler._default_python(), bundled)
                self.assertTrue(eth.ExternalAppHandler._is_dcc_host_interpreter(host))
                self.assertEqual(
                    eth.ExternalAppHandler._pip_capable_python(host), bundled
                )

    def test_linux_maya_gui_binary_installs_through_mayapy(self):
        """Linux Maya's ``sys.executable`` is ``bin/maya.bin`` (behind the
        ``bin/maya`` script): unmapped, pip was driven through the GUI binary
        itself -- launching a Maya instead of installing."""
        import tempfile

        from uitk.handlers import external_app_handler as eth

        with tempfile.TemporaryDirectory() as root:
            host = os.path.join(root, "bin", "maya.bin")
            mayapy = os.path.join(
                root, "bin", "mayapy" + (".exe" if os.name == "nt" else "")
            )
            os.makedirs(os.path.dirname(host))
            for path in (host, mayapy):
                open(path, "w").close()
            self.assertTrue(eth.ExternalAppHandler._is_dcc_host_interpreter(host))
            self.assertEqual(eth.ExternalAppHandler._pip_capable_python(host), mayapy)

    def test_falls_back_to_mayapy_sibling(self):
        import tempfile

        from uitk.handlers import external_app_handler as eth

        ext = ".exe" if os.name == "nt" else ""
        with tempfile.TemporaryDirectory() as root:
            maya = os.path.join(root, "bin", "maya" + ext)
            mayapy = os.path.join(root, "bin", "mayapy" + ext)
            os.makedirs(os.path.dirname(maya))
            for path in (maya, mayapy):
                open(path, "w").close()
            with (
                patch.object(eth.shutil, "which", return_value=None),
                patch.object(eth.sys, "executable", maya),
            ):
                self.assertEqual(eth.ExternalAppHandler._default_python(), mayapy)

    def test_last_resort_returns_sys_executable(self):
        from uitk.handlers import external_app_handler as eth

        fake_exe = "/some/standalone/python"
        with (
            patch.object(eth.shutil, "which", return_value=None),
            patch.object(eth.sys, "executable", fake_exe),
        ):
            self.assertEqual(eth.ExternalAppHandler._default_python(), fake_exe)


class TestIsImportable(unittest.TestCase):
    def test_same_interpreter_uses_find_spec(self):
        """When python == sys.executable, find_spec path is used."""
        self.assertTrue(ExternalAppHandler._is_importable("sys", sys.executable))
        self.assertFalse(
            ExternalAppHandler._is_importable(
                "definitely_not_a_real_module_xyz", sys.executable
            )
        )

    def test_different_interpreter_runs_probe(self):
        """When python differs from sys.executable, a subprocess probe runs."""
        with patch("uitk.handlers.external_app_handler.subprocess.run") as run:
            run.return_value = MagicMock(returncode=0)
            result = ExternalAppHandler._is_importable("foo", "/other/python")
        run.assert_called_once()
        self.assertTrue(result)


class TestSourceCheckoutDiscovery(unittest.TestCase):
    """A provider on the path as SOURCE must still surface its apps.

    Entry points are read from an installed distribution. Put the same
    package on ``PYTHONPATH`` instead — which is how the ecosystem reaches
    a DCC host, since pip-installing into the host's own interpreter is the
    thing we avoid — and it imports perfectly while every app it ships is
    invisible. Nothing raises on the way there either: the provider probe
    finds the package present, so install-on-demand installs nothing, and
    the registry simply answers "no app by that name" for all of them.

    So discovery reads the checkout's ``pyproject.toml`` when a provider
    has no installed metadata.
    """

    def setUp(self):
        self.pkg = "src_checkout_provider_demo"
        # Per process: two suites running at once (two sessions) shared one
        # tree, and one's tearDown deleted the other's checkout mid-test.
        self.root = os.path.join(
            os.path.dirname(__file__), "temp_tests", f"{self.pkg}_src_{os.getpid()}"
        )
        self._lay_out_package()
        self._write_pyproject(
            '[project.entry-points."uitk.external_apps.in_process"]\n'
            'demo_panel = "{pkg}.panel:DemoUI [textures,hide_maya]"\n'
            "\n"
            '[project.entry-points."uitk.external_apps"]\n'
            'demo_tool = "{pkg}.tool:DemoTool"\n'.format(pkg=self.pkg)
        )

    def tearDown(self):
        import shutil

        for entry in {self.root, getattr(self, "_on_path", self.root)}:
            while entry in sys.path:
                sys.path.remove(entry)
        sys.modules.pop(self.pkg, None)
        shutil.rmtree(self.root, ignore_errors=True)
        self._reset(_make_sb().handlers.external_app)

    @staticmethod
    def _reset(handler):
        """Put the shared handler back to empty.

        ``Switchboard`` hands out ONE handler per process, so a provider or
        a host context left behind here reaches every later test -- and a
        context tag is the quiet one, since it filters the app out of
        ``entries()`` while ``is_registered`` still says yes.
        """
        handler._apps.clear()
        handler._providers.clear()
        handler._bootstrapped.clear()
        handler.sb.context_tags = set()

    def _lay_out_package(self, subdir=""):
        """Put the package on the path, flat or under a ``src/`` directory."""
        import importlib
        import shutil

        shutil.rmtree(self.root, ignore_errors=True)
        parent = os.path.join(self.root, subdir) if subdir else self.root
        os.makedirs(os.path.join(parent, self.pkg), exist_ok=True)
        open(os.path.join(parent, self.pkg, "__init__.py"), "w").close()
        while parent in sys.path:
            sys.path.remove(parent)
        sys.path.insert(0, parent)
        self._on_path = parent
        # The finder caches a directory's contents; this tree is created and
        # recreated inside one second, so a stale listing is a real flake.
        importlib.invalidate_caches()

    def _write_pyproject(self, entry_points_toml):
        body = (
            '[project]\nname = "{pkg}"\nversion = "0.0.1"\n\n'.format(pkg=self.pkg)
            + entry_points_toml
        )
        with open(
            os.path.join(self.root, "pyproject.toml"), "w", encoding="utf-8"
        ) as fh:
            fh.write(body)

    def _handler(self):
        h = _make_sb().handlers.external_app
        self._reset(h)
        h.add_provider(self.pkg)
        return h

    def _entry(self, handler, name):
        return next((e for e in handler.entries() if e.name == name), None)

    def test_apps_register_from_the_checkout(self):
        h = self._handler()
        h.discover()
        # The declared name is the launch key — the same contract an
        # installed distribution would have handed over.
        self.assertTrue(h.is_registered("demo_panel"))

    def test_each_group_keeps_its_own_launch_mode(self):
        # Read from source, the group a declaration sits under stays the
        # only thing saying whether an app may share the host's event loop.
        h = self._handler()
        h.discover()
        self.assertEqual(self._entry(h, "demo_panel").kind, "external_in_process")
        self.assertEqual(self._entry(h, "demo_tool").kind, "external_subprocess")

    def test_extras_split_into_tags_and_host_gates(self):
        h = self._handler()
        h.discover()
        tags = self._entry(h, "demo_panel").inherited_tags
        # A host gate must not survive as a browser tag — the same split
        # the metadata path performs.
        self.assertIn("textures", tags)
        self.assertNotIn("hide_maya", tags)
        self.assertNotIn("maya", tags)

    def test_a_host_gate_read_from_source_still_hides_the_app(self):
        h = self._handler()
        h.discover()
        h.sb.context_tags = {"maya"}
        names = {e.name for e in h.entries()}
        self.assertNotIn("demo_panel", names)
        self.assertIn("demo_tool", names)

    def test_a_checkout_is_read_even_when_the_package_is_installed(self):
        """An editable install's metadata is generated ONCE, at install time.

        Add an entry point to the source afterwards and the app is invisible
        while the module it names imports perfectly — the same silent state
        as a host with no metadata at all, reached from the other direction.
        What a provider declares beside the code that will IMPORT is what
        describes the run, so it is read either way.
        """
        h = self._handler()
        with patch("importlib.metadata.distribution", return_value=MagicMock()):
            h.discover()
        self.assertTrue(h.is_registered("demo_panel"))

    def test_a_provider_with_no_pyproject_is_skipped_quietly(self):
        """This is also what an ordinary wheel install looks like.

        Nothing marks a release build as "installed"; it simply has no
        project file beside its package, which is why a checkout on the path
        can never override one.
        """
        os.remove(os.path.join(self.root, "pyproject.toml"))
        h = self._handler()
        h.discover()  # must not raise
        self.assertFalse(h.is_registered("demo_panel"))

    def test_a_malformed_pyproject_is_skipped_quietly(self):
        # A checkout caught mid-edit degrades to "no apps", never to a host
        # that cannot construct its handler at all.
        self._write_pyproject("[project.entry-points.\n")
        h = self._handler()
        h.discover()
        self.assertFalse(h.is_registered("demo_panel"))

    def test_discovery_never_imports_the_provider(self):
        # Importing a provider to find its path would run every provider's
        # package __init__ inside the host, at handler construction.
        h = self._handler()
        h.discover()
        self.assertNotIn(self.pkg, sys.modules)

    def test_source_registered_apps_are_launchable_by_name(self):
        """Registering is only half of it — ``launch`` has to resolve them.

        This is the reported symptom: a host button calls ``launch(name)``
        and gets ValueError because the registry came up empty.
        """
        import types
        from qtpy import QtWidgets

        h = self._handler()
        h.discover()
        module = self.pkg + ".panel"
        fake = types.ModuleType(module)
        fake.DemoUI = type("DemoUI", (QtWidgets.QMainWindow,), {})
        sys.modules[module] = fake
        try:
            with patch.object(ExternalAppHandler, "_is_importable", return_value=True):
                widget = h.launch("demo_panel", show=False)
            self.assertIsInstance(widget, QtWidgets.QMainWindow)
        finally:
            sys.modules.pop(module, None)

    def test_a_src_layout_checkout_is_found_too(self):
        """``src/`` puts one more directory between package and pyproject.

        Stopping the search at the first level would fail that layout the
        same silent way -- package imports, no apps, no error.
        """
        self._lay_out_package(subdir="src")
        self._write_pyproject(
            '[project.entry-points."uitk.external_apps.in_process"]\n'
            'demo_panel = "{pkg}.panel:DemoUI"\n'.format(pkg=self.pkg)
        )
        h = self._handler()
        h.discover()
        self.assertTrue(h.is_registered("demo_panel"))

    def test_another_projects_pyproject_is_not_read_as_this_ones(self):
        """Climbing can overshoot into an unrelated file; that must not count.

        A package directly under a monorepo root whose own pyproject is
        missing would otherwise be handed the ROOT project's entry points,
        registering apps that belong to something else entirely.
        """
        self._lay_out_package(subdir="src")
        self._write_pyproject(
            '[project.entry-points."uitk.external_apps.in_process"]\n'
            'demo_panel = "{pkg}.panel:DemoUI"\n'.format(pkg=self.pkg)
        )
        path = os.path.join(self.root, "pyproject.toml")
        body = (
            open(path, encoding="utf-8")
            .read()
            .replace(
                'name = "{pkg}"'.format(pkg=self.pkg), 'name = "some-other-project"'
            )
        )
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
        h = self._handler()
        h.discover()
        self.assertFalse(h.is_registered("demo_panel"))

    def test_a_name_that_only_differs_in_separators_still_matches(self):
        """PEP 503: ``my_app``, ``my-app`` and ``My.App`` are one name.

        Rejecting on that difference would refuse the provider's OWN file.
        """
        self.assertEqual(
            ExternalAppHandler._normalize_dist_name("My_Demo.App"),
            ExternalAppHandler._normalize_dist_name("my-demo-app"),
        )


class TestDesktopShortcuts(unittest.TestCase):
    """An external app's desktop launcher comes from its provider's hub: the
    top-level package of the app's module, when it declares one (the hub's own
    tests cover the hub; these pin the handler's routing)."""

    def setUp(self):
        self.handler = _make_sb().handlers.external_app
        self.handler.register("panel", module="provider.tools.panel", entry="UI")

    def test_the_hub_is_looked_up_on_the_apps_top_level_package(self):
        from uitk import ExternalAppHub

        hub = ExternalAppHub("provider")
        with patch.object(ExternalAppHandler, "_hub_of", return_value=hub) as of:
            self.assertIs(self.handler.hub_for("panel"), hub)
        of.assert_called_once_with("provider")
        self.assertIsNone(self.handler.hub_for("not_registered"))

    def test_a_shortcut_is_offered_only_where_a_hub_runs_the_app(self):
        from uitk import ExternalAppHub

        with patch.object(ExternalAppHandler, "_hub_of", return_value=None):
            self.assertFalse(self.handler.can_create_shortcut("panel"))
        with patch.object(
            ExternalAppHandler, "_hub_of", return_value=ExternalAppHub("p")
        ):
            self.assertEqual(
                self.handler.can_create_shortcut("panel"),
                sys.platform == "win32" or sys.platform.startswith("linux"),
            )
            with patch.object(sys, "platform", "darwin"):
                self.assertFalse(self.handler.can_create_shortcut("panel"))

    def test_the_shortcut_is_the_hubs_launcher_for_the_app(self):
        from uitk import ExternalAppHub

        hub = ExternalAppHub("provider")
        create = patch.object(
            ExternalAppHub, "create_shortcut", autospec=True, return_value="P.lnk"
        )
        with (
            patch.object(ExternalAppHandler, "_hub_of", return_value=hub),
            create as create,
        ):
            self.assertEqual(
                self.handler.create_shortcut("panel", "start_menu"), "P.lnk"
            )
        create.assert_called_once_with(hub, "start_menu", app="panel")

    def test_an_app_without_a_hub_says_so(self):
        with patch.object(ExternalAppHandler, "_hub_of", return_value=None):
            with self.assertRaises(ValueError) as raised:
                self.handler.create_shortcut("panel")
        self.assertIn("ExternalAppHub", str(raised.exception))


class _Prompt:
    """A recording stand-in for ``Switchboard.message_box``: the
    ``(message, *buttons) -> chosen`` contract, answering from a script."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, message, *buttons):
        self.calls.append((message, buttons))
        return self.answers.pop(0) if self.answers else (buttons or ("Ok",))[-1]


class TestVersionAwareLaunch(unittest.TestCase):
    """An install spec may carry a version range (``extapps>=0.8.0,<0.9``).

    A host that opens another product's apps by name pins the range it was
    released against, so a host update cannot leave its users on a provider
    it was never tested with. Installed but outside the range, the handler
    asks before updating and never launches the mismatched app silently;
    with no range given it behaves exactly as before.
    """

    SPEC = "fakeapp>=0.8.0,<0.9"

    def setUp(self):
        self.h = _make_sb().handlers.external_app
        self.h._apps.clear()
        self.h._providers.clear()
        self.h._bootstrapped.clear()
        self.addCleanup(setattr, self.h, "prompt", None)

    def _register(self, spec=SPEC, mode="subprocess", module="fakeapp.ui"):
        self.h.register(
            "fake",
            module=module,
            entry="FakeUI",
            install_spec=spec,
            python=sys.executable,
            mode=mode,
        )

    def _launch(self, installed, prompt=None, importable=True):
        """Launch "fake" with *installed* the version read, recording what ran."""
        self.h.prompt = prompt
        self.pm = MagicMock()
        versions = installed if isinstance(installed, list) else [installed]
        with (
            patch.object(
                _VersionGate, "installed_version", side_effect=versions
            ),
            patch.object(
                ExternalAppHandler,
                "_is_importable",
                side_effect=importable if isinstance(importable, list) else None,
                return_value=importable,
            ),
            patch("pythontk.PackageManager", return_value=self.pm) as self.pm_cls,
            patch.object(
                ExternalAppHandler, "_spawn", return_value=MagicMock()
            ) as spawn,
        ):
            self.spawn = spawn
            return self.h.launch("fake")

    def test_inside_the_range_it_launches_and_installs_nothing(self):
        self._register()
        prompt = _Prompt()
        self._launch("0.8.3", prompt)
        self.spawn.assert_called_once()
        self.pm_cls.assert_not_called()
        self.assertEqual(prompt.calls, [])

    def test_outside_the_range_yes_updates_with_the_spec_then_launches(self):
        for installed in ("0.7.9", "0.9.0"):  # below the floor, at the cap
            with self.subTest(installed=installed):
                self._register()
                prompt = _Prompt("Update")
                self._launch([installed, "0.8.4"], prompt)
                # pip is handed the RANGE, so it picks a release inside it --
                # an upgrade from below, a downgrade from above.
                self.pm.update.assert_called_once_with(self.SPEC)
                self.spawn.assert_called_once()
                ((message, buttons),) = prompt.calls
                self.assertEqual(buttons, ("Update", "Not Now"))
                self.assertIn("update", message.lower())
                self.assertIn(installed, message)
                # The cap's "<" must reach the HTML prompt escaped.
                self.assertIn("fakeapp&gt;=0.8.0,&lt;0.9", message)

    def test_outside_the_range_no_refuses_and_names_both_versions(self):
        for installed in ("0.7.9", "0.9.1"):
            with self.subTest(installed=installed):
                self._register()
                with self.assertRaises(RuntimeError) as raised:
                    self._launch(installed, _Prompt("Not Now"))
                self.assertIn(installed, str(raised.exception))
                self.assertIn(self.SPEC, str(raised.exception))
                self.spawn.assert_not_called()
                self.pm_cls.assert_not_called()

    def test_an_update_an_imported_in_process_app_needs_says_restart(self):
        import types

        top = "fakeapp_loaded_xyz"
        sys.modules[top] = types.ModuleType(top)
        self.addCleanup(sys.modules.pop, top, None)
        self._register(
            spec="fakeapp_loaded_xyz>=0.8.0,<0.9", mode="in_process", module=f"{top}.ui"
        )
        prompt = _Prompt("Update")
        with (
            patch.object(ExternalAppHandler, "_import_entry") as import_entry,
            self.assertRaises(RuntimeError) as raised,
        ):
            self._launch("0.7.0", prompt)
        self.pm.update.assert_called_once_with("fakeapp_loaded_xyz>=0.8.0,<0.9")
        # The stale import is never launched...
        import_entry.assert_not_called()
        # ... and the user is told why, in the box after the question.
        self.assertEqual(len(prompt.calls), 2)
        self.assertIn("restart", prompt.calls[1][0].lower())
        self.assertIn("restart", str(raised.exception).lower())

    def test_without_a_range_nothing_is_read_or_asked(self):
        self._register(spec="fakeapp")
        prompt = _Prompt()
        with patch.object(_VersionGate, "installed_version") as read:
            self.h.prompt = prompt
            with (
                patch.object(ExternalAppHandler, "_is_importable", return_value=True),
                patch("pythontk.PackageManager") as pm_cls,
                patch.object(
                    ExternalAppHandler, "_spawn", return_value=MagicMock()
                ) as spawn,
            ):
                self.h.launch("fake")
        read.assert_not_called()
        pm_cls.assert_not_called()
        spawn.assert_called_once()
        self.assertEqual(prompt.calls, [])

    def test_not_installed_it_installs_with_the_spec_unasked(self):
        self._register()
        prompt = _Prompt()
        self._launch(None, prompt, importable=[False, True])
        self.pm.install.assert_called_once_with(self.SPEC)
        self.spawn.assert_called_once()
        self.assertEqual(prompt.calls, [])

    def test_a_providers_range_covers_the_apps_it_ships(self):
        """Discovery registers an app under its bare distribution name; the
        host states the range once, on the provider it opens."""
        self.h.add_provider(self.SPEC, probe_module="fakeapp")
        self._register(spec="fakeapp")
        with self.assertRaises(RuntimeError) as raised:
            self._launch("0.7.0", _Prompt("Not Now"))
        self.assertIn(self.SPEC, str(raised.exception))
        # ... and a missing one installs inside it, not at the index's latest.
        self._launch(None, _Prompt(), importable=[False, True])
        self.pm.install.assert_called_once_with(self.SPEC)
        # The standalone snippet keeps the range too.
        self.assertIn(f"install_spec={self.SPEC!r}", self.h.launch_code("fake"))

    def test_a_source_checkout_outside_the_range_is_not_pip_updated(self):
        """pip cannot replace the copy that imports: say where it is instead."""
        self._register()
        prompt = _Prompt("Update")
        with (
            patch.object(
                _VersionGate, "checkout_of", return_value="/src/fakeapp"
            ),
            self.assertRaises(RuntimeError) as raised,
        ):
            self._launch("0.9.2", prompt)
        self.assertIn("/src/fakeapp", str(raised.exception))
        self.assertIn("0.9.2", str(raised.exception))
        self.assertEqual(prompt.calls, [])
        self.pm_cls.assert_not_called()

    def test_a_provider_outside_its_range_is_offered_on_a_launch_miss(self):
        """An app only the newer release ships is not registered at all, so the
        miss itself is where the stale provider is offered its update -- and a
        "Not Now" is asked again on the next click, not remembered as tried."""
        self.h.add_provider(self.SPEC, probe_module="fakeapp")
        for _ in range(2):
            self.h.prompt = _Prompt("Not Now")
            with (
                patch.object(
                    _VersionGate, "installed_version", return_value="0.7.0"
                ),
                patch.object(ExternalAppHandler, "_is_importable", return_value=True),
                patch.object(
                    ExternalAppHandler, "discover", lambda self_, groups=None: 0
                ),
                patch("pythontk.PackageManager") as pm_cls,
                self.assertRaises(RuntimeError) as raised,
            ):
                self.h.launch("only_in_0_8")
            self.assertIn("0.7.0", str(raised.exception))
            self.assertEqual(len(self.h.prompt.calls), 1)
            pm_cls.assert_not_called()


class TestInstalledVersion(unittest.TestCase):
    """The version a range is checked against is the one that will IMPORT:
    a loaded module's, a source checkout's own ``__version__`` (an editable
    install's metadata is as old as the install), else the installed
    metadata -- all read without importing the provider."""

    def setUp(self):
        self.h = _make_sb().handlers.external_app
        self.pkg = "version_probe_pkg_xyz"
        self.root = os.path.join(
            os.path.dirname(__file__), "temp_tests", f"{self.pkg}_{os.getpid()}"
        )

    def tearDown(self):
        import shutil

        while self.root in sys.path:
            sys.path.remove(self.root)
        sys.modules.pop(self.pkg, None)
        shutil.rmtree(self.root, ignore_errors=True)

    def _lay_out(self, version_line, pyproject=True):
        import importlib

        os.makedirs(os.path.join(self.root, self.pkg), exist_ok=True)
        with open(os.path.join(self.root, self.pkg, "__init__.py"), "w") as fh:
            fh.write(f'"""Probe."""\n{version_line}\n')
        if pyproject:
            with open(os.path.join(self.root, "pyproject.toml"), "w") as fh:
                fh.write(f'[project]\nname = "{self.pkg}"\ndynamic = ["version"]\n')
        sys.path.insert(0, self.root)
        importlib.invalidate_caches()

    def test_installed_metadata_answers_for_an_installed_wheel(self):
        import pythontk as ptk

        with patch.object(ptk.PackageManager, "metadata_version", return_value="0.8.1"):
            found = self.h._versions.installed_version(
                "nodist", "no_such_pkg_xyz.ui", sys.executable
            )
        self.assertEqual(found, "0.8.1")

    def test_a_source_checkout_reads_its_own_version_unimported(self):
        import pythontk as ptk

        self._lay_out('__version__ = "0.8.4"')
        # Stale editable metadata loses to the source that will import.
        with patch.object(ptk.PackageManager, "metadata_version", return_value="0.1.0"):
            found = self.h._versions.installed_version(
                self.pkg, f"{self.pkg}.ui", sys.executable
            )
        self.assertEqual(found, "0.8.4")
        self.assertNotIn(self.pkg, sys.modules)

    def test_without_metadata_a_package_reads_its_own_version(self):
        import pythontk as ptk

        self._lay_out('__version__ = "0.8.5"', pyproject=False)
        with patch.object(ptk.PackageManager, "metadata_version", return_value=None):
            self.assertEqual(
                self.h._versions.installed_version(self.pkg, self.pkg, sys.executable), "0.8.5"
            )

    def test_a_present_package_with_no_readable_version_is_not_absent(self):
        import pythontk as ptk

        self._lay_out("__version__ = compute()", pyproject=False)
        with patch.object(ptk.PackageManager, "metadata_version", return_value=None):
            self.assertEqual(
                self.h._versions.installed_version(self.pkg, self.pkg, sys.executable), ""
            )
            self.assertIsNone(
                self.h._versions.installed_version("nodist", "no_such_pkg_xyz", sys.executable)
            )

    def test_a_loaded_module_answers_for_an_in_process_launch_only(self):
        import types
        import pythontk as ptk

        mod = types.ModuleType(self.pkg)
        mod.__version__ = "0.7.0"
        sys.modules[self.pkg] = mod
        module = f"{self.pkg}.ui"
        self.assertEqual(
            self.h._versions.installed_version("x", module, sys.executable, in_process=True),
            "0.7.0",
        )
        # A subprocess launch starts a fresh interpreter, which reads the disk.
        with patch.object(ptk.PackageManager, "metadata_version", return_value="0.8.0"):
            self.assertEqual(
                self.h._versions.installed_version("x", module, sys.executable), "0.8.0"
            )

    def test_another_interpreter_is_asked_with_a_short_query(self):
        with patch("uitk.handlers._version_gate.subprocess.run") as run:
            run.return_value = MagicMock(returncode=0, stdout="0.8.2\n")
            self.assertEqual(
                self.h._versions.installed_version("extapps", "extapps.ui", "/other/python"),
                "0.8.2",
            )
            args = run.call_args.args[0]
            self.assertEqual(args[:2], ["/other/python", "-c"])
            self.assertNotIn("pip", args[2])
            run.return_value = MagicMock(returncode=3, stdout="")
            self.h._versions.forget()  # the answer above is kept until forgotten
            self.assertIsNone(
                self.h._versions.installed_version("extapps", "extapps.ui", "/other/python")
            )

    def test_another_interpreters_answer_is_kept_until_an_install(self):
        """One ``-c`` query per (interpreter, distribution) a session: it forks
        a python with a 15 s timeout, and every launch of the app asked again
        (2026-11-01). An install or update through the handler forgets it."""
        with patch("subprocess.run") as run:
            run.return_value = MagicMock(returncode=0, stdout="0.8.2\n")
            for _ in range(3):
                self.assertEqual(
                    self.h._versions.installed_version("extapps", "extapps.ui", "/other/python"),
                    "0.8.2",
                )
            self.assertEqual(run.call_count, 1)
            self.h._versions.installed_version("pythontk", "pythontk", "/other/python")
            self.h._versions.installed_version("extapps", "extapps.ui", "/third/python")
            self.assertEqual(run.call_count, 3, "each pair asked once")
            with patch("pythontk.PackageManager"):
                self.h.register(
                    "fresh", module="fresh_pkg_xyz.ui", install_spec="fresh-pkg-xyz",
                    python="/other/python",
                )
                with (
                    patch.object(
                        ExternalAppHandler, "_is_importable", side_effect=[False, True]
                    ),
                    patch.object(ExternalAppHandler, "_spawn", return_value=MagicMock()),
                    patch.object(
                        ExternalAppHandler, "_pip_capable_python", side_effect=lambda py: py
                    ),
                ):
                    self.h.launch("fresh")
            run.return_value = MagicMock(returncode=0, stdout="0.9.0\n")
            self.assertEqual(
                self.h._versions.installed_version("extapps", "extapps.ui", "/other/python"),
                "0.9.0",
                "an install forgets what was read before it",
            )


if __name__ == "__main__":
    unittest.main()
