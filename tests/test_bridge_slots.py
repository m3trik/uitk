# !/usr/bin/python
# coding=utf-8
"""ParamPanelSlots semantic-preset integration (no switchboard / .ui needed).

The DCC bridges (marmoset / substance / rizom) use *widget-state* presets. A
runner panel opts into *semantic* presets by overriding ``make_preset_store()``
to return a :class:`pythontk.PresetStore`. Presets are then ``{param_key:
value}`` run-templates shared with that workflow's headless CLI — built-in +
user tiers — captured via ``collect_param_values`` and applied via
``_apply_param_dict``.

These lock that wiring: a built-in run-template loads into the param widgets, a
Save writes a semantic preset the headless store reads back, the round-trip is
faithful, and unknown keys (knobs the panel doesn't surface) are ignored.
"""

import json
import re
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from conftest import BaseTestCase, QtBaseTestCase, QtWait, setup_qt_application

# QApplication needed because the bridge/spec modules import qtpy at load.
app = setup_qt_application()

import pythontk as ptk  # noqa: E402
from qtpy import QtCore, QtGui, QtWidgets  # noqa: E402
from uitk.switchboard import Switchboard  # noqa: E402
from uitk.bridge.slots import ParamPanelSlots  # noqa: E402
from uitk.bridge._template_combo import _TemplateCombo  # noqa: E402
from uitk.bridge.spec import (  # noqa: E402
    AttributeSpec,
    KindFactory,
    _KindFactoryInternal,
)
from uitk.bridge.formatters import Formatters  # noqa: E402
from uitk.bridge.parameters import Parameters  # noqa: E402
from uitk.managers.preset_manager import PresetManager  # noqa: E402
from uitk.managers.field_visibility import FieldVisibility  # noqa: E402
from uitk.managers.optional_package_manager import (  # noqa: E402
    OptionalPackageManager,
)


PARAMS = {
    "align_downscale": AttributeSpec(
        key="align_downscale", kind="int", default=1, minimum=1, maximum=16
    ),
    "depth_filter": AttributeSpec(
        key="depth_filter",
        kind="choice",
        default="mild",
        choices=["none", "mild", "moderate", "aggressive"],
    ),
    "face_count": AttributeSpec(
        key="face_count",
        kind="choice",
        default="medium",
        choices=["low", "medium", "high"],
    ),
}


class TestBridgeSemanticPresets(BaseTestCase):
    """Semantic-preset path of ParamPanelSlots wired to a real PresetStore."""

    def setUp(self):
        super().setUp()
        self._tmp = Path(tempfile.mkdtemp(prefix="bridge_semantic_"))
        self.builtin = self._tmp / "builtin"
        self.user = self._tmp / "user"
        self.builtin.mkdir()
        # A shipped run-template, semantic keys (what a CLI runner would write).
        (self.builtin / "specular.json").write_text(
            json.dumps(
                {
                    "_meta": {"version": 1},
                    "align_downscale": 2,
                    "depth_filter": "moderate",
                }
            ),
            encoding="utf-8",
        )

        # Build a ParamPanelSlots WITHOUT running __init__ (which needs a
        # switchboard + loaded .ui). Wire only the pieces the semantic-preset
        # path touches: the param-widget map (normally built by
        # _build_param_widgets from the registry).
        self.slots = object.__new__(ParamPanelSlots)
        self.slots._param_widgets = {
            key: KindFactory.make_widget(spec) for key, spec in PARAMS.items()
        }

        # The SAME store a headless runner would use (built-in + user tiers).
        self.store = ptk.PresetStore(
            "metashape_presets",
            "extapps",
            builtin_dir=str(self.builtin),
            user_dir=str(self.user),
        )
        # Mirror what _build_preset_controls constructs in semantic mode.
        self.mgr = PresetManager(
            preset_dir=str(self.store.user_dir),
            builtin_dir=str(self.store.builtin_dir),
            value_provider=self.slots.collect_param_values,
            value_applier=self.slots._apply_param_dict,
        )

    def tearDown(self):
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().tearDown()

    def _w(self, key):
        return self.slots._param_widgets[key]

    def test_builtin_preset_loads_into_param_widgets(self):
        n = self.mgr.load("specular")
        self.assertEqual(n, 2)  # the 2 keys the preset carried
        self.assertEqual(KindFactory.read_value(self._w("align_downscale")), 2)
        self.assertEqual(KindFactory.read_value(self._w("depth_filter")), "moderate")
        # A key the preset didn't set keeps its default (overlay semantics).
        self.assertEqual(KindFactory.read_value(self._w("face_count")), "medium")

    def test_save_writes_semantic_preset_headless_can_read(self):
        KindFactory.set_value(self._w("align_downscale"), 8)
        KindFactory.set_value(self._w("face_count"), "high")
        self.mgr.save("myrun")
        # The headless store sees the same file, keyed by semantic name.
        data = self.store.load("myrun")
        self.assertEqual(data["align_downscale"], 8)
        self.assertEqual(data["face_count"], "high")
        self.assertEqual(self.store.source("myrun"), "user")

    def test_round_trip_through_store(self):
        KindFactory.set_value(self._w("align_downscale"), 4)
        KindFactory.set_value(self._w("depth_filter"), "aggressive")
        self.mgr.save("run")
        # Mutate the widgets, then load — the applier restores the snapshot.
        KindFactory.set_value(self._w("align_downscale"), 1)
        KindFactory.set_value(self._w("depth_filter"), "none")
        self.mgr.load("run")
        self.assertEqual(KindFactory.read_value(self._w("align_downscale")), 4)
        self.assertEqual(KindFactory.read_value(self._w("depth_filter")), "aggressive")

    def test_user_preset_shadows_builtin(self):
        KindFactory.set_value(self._w("align_downscale"), 9)
        self.mgr.save("specular")  # same name as the built-in
        self.assertEqual(self.mgr.source("specular"), "user")
        self.assertEqual(self.mgr.list(), ["specular"])  # listed once
        KindFactory.set_value(self._w("align_downscale"), 1)
        self.mgr.load("specular")
        self.assertEqual(
            KindFactory.read_value(self._w("align_downscale")), 9
        )  # user won

    def test_unknown_keys_ignored(self):
        # A shared CLI preset may carry knobs this panel doesn't surface.
        applied = self.slots._apply_param_dict(
            {"align_downscale": 3, "not_a_param": 99}
        )
        self.assertEqual(applied, 1)
        self.assertEqual(KindFactory.read_value(self._w("align_downscale")), 3)


class TestBridgeLogLinkOpen(BaseTestCase):
    """The DCC-agnostic ``open`` log link is handled in the base via the
    cross-platform file-manager opener — no Maya needed — so output-dir links
    work when a panel runs as a standalone external app (the photogrammetry
    bridges' common case). Node actions still defer to the Maya dispatcher.
    """

    def test_open_action_reveals_path_without_mayatk(self):
        import os
        import re
        from unittest import mock
        from qtpy import QtCore
        import uitk.bridge.slots as bs

        slots = object.__new__(ParamPanelSlots)
        tmp = tempfile.mkdtemp(prefix="bridge_open_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        # Build the anchor exactly as LoggingMixin.log_link() does, parse the
        # href back into a QUrl (what anchorClicked delivers), and dispatch.
        href = ptk.LoggingMixin.log_link(tmp, "open", path=tmp)
        url = QtCore.QUrl(re.search(r'href="([^"]+)"', href).group(1))
        with mock.patch.object(
            bs._ParamPanelSlotsInternal, "_open_in_file_manager"
        ) as opener:
            slots._on_log_link_clicked(url)
        opener.assert_called_once()
        self.assertEqual(
            os.path.normpath(opener.call_args[0][0]), os.path.normpath(tmp)
        )


class TestBridgeDocsLink(BaseTestCase):
    """``DOCS_URL`` -> one clickable ``"<DOCS_LABEL>: <url>"`` log line at open.

    The header help is a tooltip (no clickable links), so the docs link goes to
    the log pane -- the same closing line the extapps compositor's intro
    carries. Opt-in and data-driven like ``HELP_SPEC``: the default is empty
    and logs nothing; :meth:`docs_url` is the computed-override hook. Routed
    through ``panel_log`` so a panel whose optional engine is missing (no
    bridge, no logger redirect) still shows it.
    """

    def _slots(self, docs_url=None, engine=True):
        import logging
        from types import SimpleNamespace

        class _Logger:
            def __init__(self):
                self.infos = []

            def info(self, m):
                self.infos.append(m)

        class _Bridge:
            logger = _Logger()

        slots = object.__new__(ParamPanelSlots)
        slots.LOG_TAG = "docs_test"
        if docs_url is not None:
            slots.DOCS_URL = docs_url
        slots._bridge = _Bridge() if engine else None
        slots.make_bridge = lambda: None  # only consulted when engine=False
        slots.ui = SimpleNamespace(txt000=QtWidgets.QTextBrowser())
        slots.sb = SimpleNamespace(logger=logging.getLogger("uitk_test_docs"))
        return slots

    def test_default_is_no_link(self):
        slots = self._slots()
        slots._show_docs_link()
        self.assertEqual(slots._bridge.logger.infos, [])
        self.assertEqual(slots.ui.txt000.toPlainText(), "")

    def test_declared_url_logs_label_and_anchor(self):
        url = "https://github.com/m3trik/extapps/blob/main/docs/x.md"
        slots = self._slots(docs_url=url)
        slots.DOCS_LABEL = "Tuning guide"
        slots._show_docs_link()
        self.assertEqual(len(slots._bridge.logger.infos), 1)
        line = slots._bridge.logger.infos[0]
        self.assertTrue(line.startswith("Tuning guide: "), line)
        self.assertIn(f'<a href="{url}">{url}</a>', line)

    def test_docs_url_hook_overrides_the_attr(self):
        class _Computed(ParamPanelSlots):
            DOCS_URL = "https://static.invalid/"

            def docs_url(self):
                return "https://computed.invalid/page"

        slots = self._slots()
        slots.__class__ = _Computed
        slots._show_docs_link()
        self.assertIn("computed.invalid/page", slots._bridge.logger.infos[0])
        self.assertNotIn("static.invalid", slots._bridge.logger.infos[0])

    def test_missing_engine_still_shows_the_link(self):
        """No bridge -> ``panel_log`` appends straight to the pane; the docs
        are needed most exactly when the engine isn't installed."""
        url = "https://github.com/m3trik/extapps#readme"
        slots = self._slots(docs_url=url, engine=False)
        slots._show_docs_link()
        app.processEvents()
        self.assertIn(url, slots.ui.txt000.toPlainText())
        self.assertIn(f'href="{url}"', slots.ui.txt000.toHtml())

    def test_missing_engine_still_links_an_address_a_line_gives(self):
        """The pane's own append links bare addresses the way the log
        handler does -- an install page matters most with no engine."""
        url = "https://example.test/install"
        slots = self._slots(engine=False)
        slots.panel_log(f"Install it from {url}.")
        app.processEvents()
        self.assertIn(f"from {url}.", slots.ui.txt000.toPlainText())
        self.assertIn(f'href="{url}"', slots.ui.txt000.toHtml())


class TestRequireOutputDir(BaseTestCase):
    """``require_output_dir`` resolution order, incl. the ``TEMP_OUTPUT_FALLBACK``
    tier that lets an unsaved scene hand off without the user picking a path
    (Substance / Marmoset) while leaving the hard error for bridges that need a
    real location (Unity)."""

    def _make(
        self, require=True, temp_fallback=False, default="", typed="", tag="test_bridge"
    ):
        from qtpy import QtWidgets

        class _Logger:
            def __init__(self):
                self.infos, self.errors = [], []

            def info(self, m):
                self.infos.append(m)

            def error(self, m):
                self.errors.append(m)

        class _Bridge:
            def __init__(self):
                self.logger = _Logger()

        slots = object.__new__(ParamPanelSlots)
        slots.REQUIRE_OUTPUT_DIR = require
        slots.TEMP_OUTPUT_FALLBACK = temp_fallback
        slots.LOG_TAG = tag
        slots._output_dir_edit = QtWidgets.QLineEdit()
        slots._output_dir_edit.setText(typed)
        slots._bridge = _Bridge()
        slots.default_output_dir = lambda: default
        return slots

    def test_typed_value_wins(self):
        s = self._make(typed="  C:/pick  ")
        self.assertEqual(s.require_output_dir(), "C:/pick")

    def test_scene_default_used_and_written_back(self):
        s = self._make(default="D:/scene")
        self.assertEqual(s.require_output_dir(), "D:/scene")
        self.assertEqual(s._output_dir_edit.text(), "D:/scene")
        self.assertTrue(
            any("scene/workspace default" in m for m in s._bridge.logger.infos)
        )

    def test_no_temp_fallback_errors(self):
        # Unity-style: nothing resolves and temp fallback off -> None + error, unchanged.
        s = self._make(default="", temp_fallback=False)
        self.assertIsNone(s.require_output_dir())
        self.assertTrue(s._bridge.logger.errors)
        self.assertFalse(s._bridge.logger.infos)

    def test_temp_fallback_creates_written_back_and_cleans_up(self):
        import os
        from uitk.bridge.slots import _ParamPanelSlotsInternal

        tag = "test_bridge_temp"
        self.addCleanup(_ParamPanelSlotsInternal._remove_bridge_temp_dir, tag)
        s = self._make(default="", temp_fallback=True, tag=tag)
        r = s.require_output_dir()
        self.assertTrue(r and os.path.isdir(r))
        self.assertEqual(s._output_dir_edit.text(), r)
        self.assertFalse(s._bridge.logger.errors)
        self.assertTrue(any("temporary folder" in m for m in s._bridge.logger.infos))
        # Reused across sends for the same tag (same process).
        s2 = self._make(default="", temp_fallback=True, tag=tag)
        self.assertEqual(s2.require_output_dir(), r)
        # An early reclaim removes the directory.
        _ParamPanelSlotsInternal._remove_bridge_temp_dir(tag)
        self.assertFalse(os.path.isdir(r))
        self.assertNotIn(tag, _ParamPanelSlotsInternal._BRIDGE_TEMP_DIRS)

    def test_temp_fallback_outlives_the_host_process(self):
        """The fallback folder must survive the host's exit.

        Regression: it was a ``session`` store, removed when the host exited,
        while the Painter / Toolbag project the send built still pointed into
        it. It is now a detached store that the age sweep reclaims. The child
        process is the host: it allocates the folder and exits normally, so
        every exit hook runs.  Added: 2026-10-13
        """
        import os
        import subprocess
        import sys

        tag = "test_bridge_outlives"
        code = (
            "from uitk.bridge.slots import ParamPanelSlots as M\n"
            f"print(M.ensure_bridge_temp_dir({tag!r}))\n"
        )
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in sys.path if p))
        out = subprocess.run(
            [sys.executable, "-c", code],
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        path = out.stdout.strip().splitlines()[-1]
        self.addCleanup(shutil.rmtree, path, True)
        self.assertTrue(os.path.isdir(path), f"removed at host exit: {path}")
        marker = os.path.join(os.path.dirname(path), ptk.TempArtifacts.STORE_MARKER)
        with open(marker, encoding="utf-8") as fh:
            age = json.load(fh)["max_age_days"]
        self.assertIsNotNone(age, "the store must declare an age so it is swept")

    def test_bridge_temp_dir_survives_a_killed_host(self):
        """A host that dies skips ``atexit``; the leftover must still be reclaimable.

        Regression: the directory used to be a hand-rolled
        ``<temp>/uitk_bridge/<tag>_<pid>`` whose ONLY cleanup was the exit hook.
        DCC hosts are routinely killed, so each of those left a folder behind
        with nothing able to reclaim it. Routed through ``ptk.TempArtifacts``
        it joins a swept prefix namespace instead.  Added: 2026-08-18
        """
        import os
        import shutil
        import time

        import pythontk as ptk

        from uitk.bridge.slots import _ParamPanelSlotsInternal

        tag = "test_bridge_swept"
        self.addCleanup(_ParamPanelSlotsInternal._remove_bridge_temp_dir, tag)
        s = self._make(default="", temp_fallback=True, tag=tag)
        path = s.require_output_dir()
        self.addCleanup(shutil.rmtree, path, True)
        self.assertTrue(os.path.isdir(path))

        # Simulate the killed host: the process is gone, so the exit hook never
        # ran and the in-process registry is gone with it.
        _ParamPanelSlotsInternal._BRIDGE_TEMP_DIRS.pop(tag, None)
        self.assertTrue(os.path.isdir(path), "precondition: the leftover is on disk")

        # Backdate it into a PREVIOUS session, which is the case being modeled.
        # `max_age_days=0` cannot express it: `sweep_stale` skips an entry whose
        # `st_mtime >= cutoff`, and on Windows a directory created in the same
        # clock tick reports st_mtime == time.time() exactly -- so the leftover
        # survived its own sweep about two runs in three. Backdating is
        # deterministic at any clock granularity.
        past = time.time() - 2 * 86400
        os.utime(path, (past, past))

        # A later run allocating the same namespace reclaims it by age.
        swept = ptk.TempArtifacts(f"uitk_bridge_{tag}", max_age_days=1).sweep_stale()
        self.assertIn(os.path.normcase(path), [os.path.normcase(p) for p in swept])
        self.assertFalse(os.path.isdir(path))

    def test_require_output_dir_false_short_circuits(self):
        s = self._make(require=False, temp_fallback=True, default="")
        self.assertEqual(s.require_output_dir(), "")

    def test_transient_mode_skips_the_scene_default(self):
        """A mode whose Output Dir is scratch must not adopt the scene dir.

        Regression: a Marmoset bake roundtrip consumes its own hand-off
        artifacts, but the blank field resolved to the scene/workspace dir and
        left them beside the scene file. The bridge allocates -- and deletes --
        its own scratch instead, so this tier hands it an empty string.
        Added: 2026-08-18
        """
        s = self._make(default="D:/scene", temp_fallback=True)
        s.TRANSIENT_OUTPUT_MODES = ("round_trip",)
        self.assertEqual(s.require_output_dir("round_trip"), "")
        # Nothing is written back -- a scratch path in the field would read as
        # a user choice on the NEXT run.
        self.assertEqual(s._output_dir_edit.text(), "")
        self.assertFalse(s._bridge.logger.errors)
        # Any other mode is unchanged.
        self.assertEqual(s.require_output_dir("send_to"), "D:/scene")

    def test_transient_mode_still_honors_a_typed_value(self):
        """An explicitly named dir wins even for a transient mode. Added: 2026-08-18"""
        s = self._make(typed="C:/pick", default="D:/scene")
        s.TRANSIENT_OUTPUT_MODES = ("round_trip",)
        self.assertEqual(s.require_output_dir("round_trip"), "C:/pick")


class LogLinkDispatchTest(unittest.TestCase):
    """The dependency-inverted log-panel link registry.

    uitk handles ``action://open`` itself and delegates node actions
    (``select`` / ``reveal``) to handlers the DCC packages register — so uitk
    never imports mayatk/blendertk. Exercises the real
    ``ParamPanelSlots._on_log_link_clicked`` against a minimal fake ``self``.
    """

    def setUp(self):
        from uitk.bridge.slots import _ParamPanelSlotsInternal

        self._registry = _ParamPanelSlotsInternal._LOG_LINK_HANDLERS
        self._saved = list(self._registry)
        self._registry.clear()

    def tearDown(self):
        self._registry[:] = self._saved

    @staticmethod
    def _fake_slots():
        import logging
        import types

        return types.SimpleNamespace(
            bridge=types.SimpleNamespace(logger=logging.getLogger("test_log_link"))
        )

    @staticmethod
    def _dispatch(url_str):
        from qtpy.QtCore import QUrl

        ParamPanelSlots._on_log_link_clicked(
            LogLinkDispatchTest._fake_slots(), QUrl(url_str)
        )

    def test_register_is_idempotent(self):
        from uitk.bridge.slots import ParamPanelSlots

        def handler(url, logger):
            return True

        ParamPanelSlots.register_log_link_handler(handler)
        ParamPanelSlots.register_log_link_handler(handler)
        self.assertEqual(self._registry.count(handler), 1)

    def test_public_registrar_is_the_class_method(self):
        # register_log_link_handler is now a staticmethod on ParamPanelSlots
        # (class-only; no module-level re-export). The class is exported from
        # both uitk.bridge and uitk.bridge.slots.
        from uitk.bridge import ParamPanelSlots as reexported
        from uitk.bridge.slots import ParamPanelSlots as canonical

        self.assertIs(reexported, canonical)
        self.assertTrue(callable(canonical.register_log_link_handler))

    def test_registered_handler_receives_non_open_action(self):
        from uitk.bridge.slots import ParamPanelSlots

        seen = []

        def handler(url, logger):
            seen.append(url.host())
            return True

        ParamPanelSlots.register_log_link_handler(handler)
        self._dispatch("action://select?node=pCube1")
        self.assertEqual(seen, ["select"])

    def test_first_handler_to_report_handled_short_circuits(self):
        from uitk.bridge.slots import ParamPanelSlots

        order = []
        ParamPanelSlots.register_log_link_handler(
            lambda u, log: (order.append("a"), True)[1]
        )
        ParamPanelSlots.register_log_link_handler(
            lambda u, log: (order.append("b"), True)[1]
        )
        self._dispatch("action://reveal?node=x")
        self.assertEqual(order, ["a"])  # 'b' never tried once 'a' handled it

    def test_handler_returning_false_falls_through(self):
        from uitk.bridge.slots import ParamPanelSlots

        order = []
        ParamPanelSlots.register_log_link_handler(
            lambda u, log: (order.append("a"), False)[1]
        )
        ParamPanelSlots.register_log_link_handler(
            lambda u, log: (order.append("b"), True)[1]
        )
        self._dispatch("action://select?node=x")
        self.assertEqual(order, ["a", "b"])

    def test_raising_handler_does_not_shadow_the_next(self):
        from uitk.bridge.slots import ParamPanelSlots

        order = []

        def boom(url, logger):
            order.append("boom")
            raise RuntimeError("handler blew up")

        ParamPanelSlots.register_log_link_handler(boom)
        ParamPanelSlots.register_log_link_handler(
            lambda u, log: (order.append("ok"), True)[1]
        )
        self._dispatch("action://select?node=x")  # must not raise
        self.assertEqual(order, ["boom", "ok"])

    def test_open_action_never_reaches_handlers(self):
        from uitk.bridge.slots import ParamPanelSlots

        reached = []
        ParamPanelSlots.register_log_link_handler(
            lambda u, log: (reached.append(1), True)[1]
        )
        self._dispatch("action://open?path=")  # empty path → internal no-op
        self.assertEqual(reached, [])

    def test_empty_registry_no_ops(self):
        # No DCC registered (standalone app): a node action is silently ignored.
        self._dispatch("action://select?node=x")  # no handler, no exception

    def test_copy_action_puts_its_text_on_the_clipboard(self):
        """A log line's [copy] link (``log_link(..., "copy", text=...)``) is
        DCC-agnostic, like ``open``: handled here, said in the log, and never
        handed to a DCC dispatcher. The text round-trips exactly, read the way
        the pane reads it -- the link's HTML parsed by a QTextBrowser, its href
        made a QUrl as ``anchorClicked`` makes it: a ``+``, ``&`` or ``=``, a
        query and fragment of the link's own, ``%`` escapes, spaces and
        non-ASCII all survive the query string."""
        import types
        from qtpy.QtCore import QUrl
        from uitk.bridge.slots import ParamPanelSlots

        reached, said = [], []
        ParamPanelSlots.register_log_link_handler(
            lambda u, log: (reached.append(1), True)[1]
        )
        slots = types.SimpleNamespace(
            bridge=self._fake_slots().bridge,
            panel_log=lambda message, level="info": said.append(message),
        )
        pane = QtWidgets.QTextBrowser()
        for text in (
            "https://share.example.test/a+b?x=1&y=café",
            "https://share.example.test/p q/100%?k=a%20b&r=%2B;s=★#view=top",
        ):
            with self.subTest(text=text):
                said.clear()
                pane.setHtml(ptk.LoggingMixin.log_link("[copy]", "copy", text=text))
                href = pane.document().find("[copy]").charFormat().anchorHref()
                QtWidgets.QApplication.clipboard().setText("")
                ParamPanelSlots._on_log_link_clicked(slots, QUrl(href))
                self.assertEqual(QtWidgets.QApplication.clipboard().text(), text)
                self.assertEqual(len(said), 1, said)
                self.assertIn("copied", said[0].lower())
        self.assertEqual(reached, [], "a copy link reached a DCC dispatcher")


class TestPathWidgetPresetPersistence(BaseTestCase):
    """A ``path``-kind widget's inner QLineEdit must be name-keyed so it
    survives widget-state presets.

    Historically the DCC bridges snapshotted the value-bearing *child*,
    substituting the container's ``_line_edit`` into the managed set, because
    ``PresetManager`` could not read a composite container at all. That is no
    longer how it works (see :class:`TestKindWidgetPresetRoundTrip`), but the
    inner edit keeps its objectName: ``_capture_values`` / ``load`` skip
    empty-objectName widgets, and an unnamed child is a trap either way.
    """

    def test_path_inner_edit_has_objectname(self):
        w = KindFactory.make_widget(AttributeSpec(key="render_output", kind="path"))
        self.assertEqual(w._line_edit.objectName(), "render_output")


class TestBrowseRowUsesTheOptionBox(BaseTestCase):
    """The ``path`` and ``file`` rows are one row with two dialog modes.

    Both used to hand-roll a line edit beside a ``"..."`` push button and
    drive ``QFileDialog`` themselves -- which is the option box's entire job,
    and the two copies had already drifted, only one anchoring the dialog on
    the current value. What the plugins bring is not only less code: the
    clear button hides itself while the field is empty, so a row cannot offer
    to clear nothing, and both controls are icons sized to the row rather
    than a text button that reads as a third value.
    """

    KINDS = ("path", "file", "files")

    def _row(self, **kwargs):
        widget = KindFactory.make_widget(AttributeSpec(key="src", **kwargs))
        self.addCleanup(widget.deleteLater)
        return widget

    @staticmethod
    def _buttons(row):
        return {
            button.objectName().rsplit("_", 1)[-1]: button
            for button in row.findChildren(QtWidgets.QAbstractButton)
        }

    def test_both_kinds_carry_a_clear_and_a_browse(self):
        for kind in self.KINDS:
            with self.subTest(kind=kind):
                self.assertEqual(
                    set(self._buttons(self._row(kind=kind))),
                    {"ClearOption", "BrowseOption"},
                )

    def test_the_buttons_carry_real_icons(self):
        # A misspelled icon name yields an EMPTY QIcon and the button paints
        # blank -- with no error, which is why this is asserted and not seen.
        for kind in self.KINDS:
            for name, button in self._buttons(self._row(kind=kind)).items():
                with self.subTest(kind=kind, button=name):
                    self.assertFalse(button.icon().isNull())

    def test_the_browse_tooltip_says_which_dialog_opens(self):
        # The two rows are identical on screen; the icon cannot say whether
        # it will ask for a folder or a file.
        folder = self._buttons(self._row(kind="path"))["BrowseOption"]
        chooser = self._buttons(self._row(kind="file"))["BrowseOption"]
        several = self._buttons(self._row(kind="files"))["BrowseOption"]
        self.assertIn("folder", folder.toolTip().lower())
        self.assertIn("file", chooser.toolTip().lower())
        self.assertIn("files", several.toolTip().lower())
        self.assertEqual(
            len({folder.toolTip(), chooser.toolTip(), several.toolTip()}), 3
        )

    def test_a_files_row_holds_the_whole_pick(self):
        """A multi-select writes only its FIRST path to a plain field; the
        ``files`` row is the whole pick, read back as a list -- and typed
        paths, a single one, or none read the same way."""
        from unittest.mock import patch

        row = self._row(kind="files", choices=["*.glb"])
        picked = ["C:/assets/room.glb", "C:/assets/props.glb"]
        with patch.object(
            QtWidgets.QFileDialog, "getOpenFileNames", return_value=(picked, "")
        ) as dialog:
            self._buttons(row)["BrowseOption"].click()
        self.assertIn("*.glb", dialog.call_args.args[3])
        self.assertEqual(
            row._line_edit.text(), "C:/assets/room.glb; C:/assets/props.glb"
        )
        self.assertEqual(KindFactory.read_value(row), picked)
        row._line_edit.setText(" C:/a.glb ;;C:/b.glb; ")
        self.assertEqual(KindFactory.read_value(row), ["C:/a.glb", "C:/b.glb"])
        KindFactory.set_value(row, "C:/one.glb")
        self.assertEqual(KindFactory.read_value(row), ["C:/one.glb"])
        KindFactory.set_value(row, [])
        self.assertEqual(KindFactory.read_value(row), [])

    def test_clear_appears_only_when_there_is_something_to_clear(self):
        row = self._row(kind="file")
        row.show()
        self.addCleanup(row.hide)
        clear = self._buttons(row)["ClearOption"]
        QtWidgets.QApplication.processEvents()
        self.assertFalse(clear.isVisible(), "an empty field offered to clear itself")

        row._line_edit.setText("C:/assets/hero.glb")
        QtWidgets.QApplication.processEvents()
        self.assertTrue(clear.isVisible())

    def test_clicking_clear_empties_the_field(self):
        row = self._row(kind="file")
        row.show()
        self.addCleanup(row.hide)
        row._line_edit.setText("C:/assets/hero.glb")
        QtWidgets.QApplication.processEvents()
        # Clicked rather than inspected: the button is wired by the plugin,
        # and reading its existence proves nothing about what it does.
        self._buttons(row)["ClearOption"].click()
        QtWidgets.QApplication.processEvents()
        self.assertEqual(KindFactory.read_value(row), "")

    def test_the_browse_button_is_always_offered(self):
        # Unlike clear, an empty field is exactly when browse is wanted.
        row = self._row(kind="file")
        row.show()
        self.addCleanup(row.hide)
        QtWidgets.QApplication.processEvents()
        self.assertTrue(self._buttons(row)["BrowseOption"].isVisible())

    def test_the_inner_edit_keeps_the_key_as_its_objectname(self):
        # Same contract as before the rewrite: preset capture skips a child
        # with an empty objectName, so an unnamed edit drops the param.
        for kind in self.KINDS:
            with self.subTest(kind=kind):
                self.assertEqual(self._row(kind=kind)._line_edit.objectName(), "src")


class TestPlaceholderExplainsAnEmptyField(BaseTestCase):
    """``AttributeSpec.placeholder`` reaches every line-edit kind.

    A field that does something specific when left empty -- prompts on use,
    or falls back to a computed default -- looks merely unset without it, and
    a tooltip only helps a user who already suspects there is something to
    ask about.
    """

    CASES = (("str", False), ("path", True), ("file", True), ("files", True))

    def test_the_placeholder_reaches_the_editable_field(self):
        for kind, composite in self.CASES:
            with self.subTest(kind=kind):
                widget = KindFactory.make_widget(
                    AttributeSpec(key="src", kind=kind, placeholder="asked on use")
                )
                edit = widget._line_edit if composite else widget
                self.assertEqual(edit.placeholderText(), "asked on use")

    def test_no_placeholder_leaves_the_field_bare(self):
        # The default must not invent text: an empty gray string still paints.
        for kind, composite in self.CASES:
            with self.subTest(kind=kind):
                widget = KindFactory.make_widget(AttributeSpec(key="src", kind=kind))
                edit = widget._line_edit if composite else widget
                self.assertEqual(edit.placeholderText(), "")

    def test_a_placeholder_is_not_a_value(self):
        # It must never be read back as one -- a push would receive the
        # explanation as a path.
        widget = KindFactory.make_widget(
            AttributeSpec(key="src", kind="file", placeholder="asked on use")
        )
        self.assertEqual(KindFactory.read_value(widget), "")

    def test_an_int_field_says_what_its_minimum_means(self):
        """A number field has no EMPTY state, so the minimum is its "unset" --
        a bridge's "0 uses the Quality tier". Shown as that sentence, not as a
        0 the user would read as zero samples; read back, it is still the number."""
        widget = KindFactory.make_widget(
            AttributeSpec(
                key="n",
                kind="int",
                minimum=-1,
                maximum=16,
                default=-1,
                placeholder="From Quality",
            )
        )
        self.assertEqual(widget.specialValueText(), "From Quality")
        self.assertEqual(widget.text(), "From Quality")
        self.assertEqual(KindFactory.read_value(widget), -1)
        widget.setValue(3)
        self.assertEqual(widget.text(), "3")

    def test_an_int_field_without_one_shows_its_minimum_as_a_number(self):
        widget = KindFactory.make_widget(
            AttributeSpec(key="n", kind="int", minimum=0, default=0)
        )
        self.assertEqual(widget.specialValueText(), "")
        self.assertEqual(widget.text(), "0")

    def test_the_tooltip_names_an_unset_default_as_the_field_shows_it(self):
        """The row says "From Quality"; its tooltip must not say "Default: -1"."""
        from uitk.bridge.tooltip import Tooltip

        tip = Tooltip.format_param_tooltip(
            AttributeSpec(
                key="n", kind="int", minimum=-1, default=-1, placeholder="From Quality"
            )
        )
        self.assertIn("From Quality", tip)
        plain = Tooltip.format_param_tooltip(
            AttributeSpec(key="n", kind="int", minimum=-1, default=2)
        )
        self.assertNotIn("From Quality", plain)

    def test_the_range_row_names_its_bounds_in_words(self):
        """Both bounds, the lower alone, the upper alone: a missing bound is
        a word, never a dash."""
        import re

        from uitk.bridge.tooltip import Tooltip

        cases = (
            (dict(minimum=0, maximum=10), "Range 0 to 10"),
            (dict(minimum=0), "Range 0 or more"),
            (dict(maximum=10), "Range 10 or less"),
        )
        for bounds, expected in cases:
            with self.subTest(**bounds):
                tip = Tooltip.format_param_tooltip(
                    AttributeSpec(key="n", kind="int", default=1, **bounds)
                )
                text = " ".join(re.sub(r"<[^>]+>", " ", tip).split())
                self.assertIn(f"{expected} Default", text)


class TestKindWidgetPresetRoundTrip(BaseTestCase):
    """Every kind the bridges build must survive a widget-state preset.

    ``PresetManager`` reads and writes a ``KindFactory``-built widget through the
    handler that built it (the ``_attr_kind`` stamp), so the managed set is now
    the real widgets rather than substituted inner children. Before that, the
    isinstance ladder returned ``None`` for a composite container and
    ``_capture_values`` dropped the key: ``check_list`` and ``file_list`` params
    neither saved nor restored, silently.
    """

    CASES = (
        ("render_output", dict(kind="path"), "C:/renders/hero.png"),
        ("source_file", dict(kind="file"), "C:/assets/hero.glb"),
        ("source_files", dict(kind="files"), ["C:/a/room.glb", "C:/a/props.glb"]),
        ("scripts", dict(kind="check_list", choices=["a", "b", "c"]), ["a", "c"]),
        ("meshes", dict(kind="file_list"), ["C:/m/a.fbx", "C:/m/b.fbx"]),
        ("scale", dict(kind="float", default=1.0), 2.5),
        ("clear", dict(kind="bool", default=False), True),
        ("shader", dict(kind="choice", choices=["x", "y"], default="x"), "y"),
        (
            "affix",
            dict(kind="affix", default={"text": "", "mode": "auto"}),
            {"text": "_hero", "mode": "suffix"},
        ),
    )

    def _round_trip(self, key, spec_kw, value, empty):
        tmp = Path(tempfile.mkdtemp(prefix="bridge_kind_preset_"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)

        widget = KindFactory.make_widget(AttributeSpec(key=key, **spec_kw))
        KindFactory.set_value(widget, value)

        # Exactly what _build_preset_controls now passes: the kind-built widgets.
        mgr = PresetManager.from_widgets(preset_dir=tmp / "user", widgets=[widget])
        mgr.save("p")

        saved = json.loads((tmp / "user" / "p.json").read_text(encoding="utf-8"))
        self.assertEqual(saved.get(key), value, f"{key} never reached disk")

        KindFactory.set_value(widget, empty)
        self.assertEqual(KindFactory.read_value(widget), empty)
        mgr.load("p")
        self.assertEqual(
            KindFactory.read_value(widget), value, f"{key} did not restore"
        )

    def test_every_kind_round_trips(self):
        empties = {
            "path": "",
            "file": "",
            "files": [],
            "check_list": [],
            "file_list": [],
            "float": 0.0,
            "bool": False,
            "choice": "x",
            "affix": {"text": "", "mode": "auto"},
        }
        for key, spec_kw, value in self.CASES:
            with self.subTest(kind=spec_kw["kind"]):
                self._round_trip(key, spec_kw, value, empties[spec_kw["kind"]])


class TestActionKind(BaseTestCase):
    """The ``action`` kind -- a row of command buttons, not a value.

    ``read`` returns None (nothing to collect or preset), the change-wirer is
    a deliberate no-op (clicks never dirty a preset), and
    ``ParamPanelSlots._wire_action_params`` connects each action id to the
    same-named slot method -- or disables the button when none exists.
    """

    CHOICES = [
        ("Set From Selection", "do_set", "primary tip"),
        ("Clear", "do_clear"),
    ]

    def _widget(self, **kwargs):
        return KindFactory.make_widget(
            AttributeSpec(key="acts", kind="action", **kwargs)
        )

    def test_buttons_built_and_exposed(self):
        w = self._widget(choices=self.CHOICES)
        self.assertEqual(sorted(w._action_buttons), ["do_clear", "do_set"])
        self.assertEqual(w._action_buttons["do_set"].text(), "Set From Selection")
        self.assertEqual(w._action_buttons["do_set"].toolTip(), "primary tip")

    def test_read_none_write_and_connect_are_noops(self):
        w = self._widget(choices=self.CHOICES)
        self.assertIsNone(KindFactory.read_value(w))
        KindFactory.set_value(w, "anything")  # must not raise
        # The no-op wirer: a click after connect_changed must NOT fire the
        # callback (preset dirty-tracking ignores commands).
        fired = []
        KindFactory.connect_changed(w, lambda *_: fired.append(1))
        w._action_buttons["do_set"].click()
        self.assertEqual(fired, [])

    def test_wire_action_params_connects_and_disables(self):
        slot = ParamPanelSlots.__new__(ParamPanelSlots)
        w = self._widget(choices=self.CHOICES)
        slot._param_widgets = {"acts": w}
        calls = []
        slot.do_set = lambda *a: calls.append("set")  # 'do_clear' left absent
        slot._wire_action_params()
        w._action_buttons["do_set"].click()
        self.assertEqual(calls, ["set"])
        self.assertTrue(w._action_buttons["do_set"].isEnabled())
        self.assertFalse(w._action_buttons["do_clear"].isEnabled())
        self.assertIn("do_clear", w._action_buttons["do_clear"].toolTip())

    def test_collect_param_values_excludes_action_rows(self):
        slot = ParamPanelSlots.__new__(ParamPanelSlots)
        slot._param_widgets = {
            "acts": self._widget(choices=self.CHOICES),
            "depth": KindFactory.make_widget(
                AttributeSpec(key="depth", kind="int", default=3)
            ),
        }
        self.assertEqual(slot.collect_param_values(), {"depth": 3})


class TestActionKindIconButtons(BaseTestCase):
    """A 4th ``choices`` element turns a secondary action into an icon button.

    It rides the PRIMARY action's option box rather than taking a second
    full-width label, and stays addressable through ``_action_buttons`` so
    neither the wiring nor the disable path has to know which shape it got.
    """

    CHOICES = [
        ("Set From Selection", "do_set", "primary tip"),
        ("Select", "do_select", "select tip", "select"),
        ("Clear", "do_clear", "clear tip", "clear"),
    ]

    def _widget(self):
        return KindFactory.make_widget(
            AttributeSpec(key="acts", kind="action", choices=self.CHOICES)
        )

    def test_icon_entries_render_as_icons_and_text_entries_do_not(self):
        w = self._widget()
        buttons = w._action_buttons
        self.assertEqual(sorted(buttons), ["do_clear", "do_select", "do_set"])
        self.assertEqual(buttons["do_set"].text(), "Set From Selection")
        self.assertTrue(buttons["do_set"].icon().isNull())
        for key in ("do_select", "do_clear"):
            with self.subTest(action=key):
                self.assertEqual(buttons[key].text(), "")
                self.assertFalse(buttons[key].icon().isNull())
                self.assertEqual(buttons[key].toolTip(), f"{key.split(chr(95))[1]} tip")

    def test_icon_actions_wire_and_disable_like_text_ones(self):
        slot = ParamPanelSlots.__new__(ParamPanelSlots)
        w = self._widget()
        slot._param_widgets = {"acts": w}
        calls = []
        slot.do_set = lambda *a: calls.append("set")
        slot.do_select = lambda *a: calls.append("select")
        # 'do_clear' left absent -- its icon button must disable, not fail.
        slot._wire_action_params()
        w._action_buttons["do_set"].click()
        w._action_buttons["do_select"].click()
        self.assertEqual(calls, ["set", "select"])
        self.assertTrue(w._action_buttons["do_select"].isEnabled())
        self.assertFalse(w._action_buttons["do_clear"].isEnabled())
        self.assertIn("do_clear", w._action_buttons["do_clear"].toolTip())

    def test_greying_the_row_widget_takes_the_icon_buttons_with_it(self):
        """``set_param_enabled`` grays the ROW, and the icons live inside it.

        An icon that stayed live would act on a row the panel has just
        declared inert -- the same trap the affix picker fell into by being
        wrapped OUTSIDE its row.
        """
        widget = self._widget()
        widget.setEnabled(False)
        for key, button in widget._action_buttons.items():
            with self.subTest(action=key):
                self.assertFalse(button.isEnabled())

    def test_a_leading_icon_entry_still_gets_a_labelled_primary(self):
        """An all-icon row would have no option-box host and no label."""
        w = KindFactory.make_widget(
            AttributeSpec(
                key="acts",
                kind="action",
                choices=[("Only", "do_only", "tip", "select")],
            )
        )
        self.assertEqual(w._action_buttons["do_only"].text(), "Only")

    def test_action_rows_still_carry_no_value(self):
        self.assertIsNone(KindFactory.read_value(self._widget()))


class TestAffixKind(BaseTestCase):
    """The ``affix`` kind -- a text field plus uitk's tri-state mode picker.

    Its value is composite (``{"text", "mode"}``) so a preset restores which
    SIDE the affix lands on, not just its spelling; ``affix_parts`` is how a
    headless consumer turns one into the pair it applies.
    """

    def _widget(self, default=None):
        return KindFactory.make_widget(
            AttributeSpec(key="affix", kind="affix", default=default)
        )

    def test_reads_text_and_mode(self):
        w = self._widget({"text": "hero_", "mode": "prefix"})
        self.assertEqual(KindFactory.read_value(w), {"text": "hero_", "mode": "prefix"})

    def test_write_accepts_a_bare_string_as_auto(self):
        """A preset written before this kind existed carries a plain str."""
        w = self._widget()
        KindFactory.set_value(w, "_hero")
        self.assertEqual(KindFactory.read_value(w), {"text": "_hero", "mode": "auto"})

    def test_an_unknown_mode_falls_back_to_auto(self):
        w = self._widget()
        KindFactory.set_value(w, {"text": "x", "mode": "sideways"})
        self.assertEqual(KindFactory.read_value(w)["mode"], "auto")

    def test_change_fires_for_both_the_text_and_the_mode(self):
        w = self._widget()
        seen = []
        KindFactory.connect_changed(w, seen.append)
        KindFactory.set_value(w, {"text": "hero_", "mode": "auto"})
        self.assertTrue(seen, "typing did not fire the change wirer")
        before = len(seen)
        option = _KindFactoryInternal._affix_option(w._line_edit)
        option._cycle()
        self.assertGreater(
            len(seen), before, "cycling the mode did not fire the change wirer"
        )
        self.assertEqual(seen[-1]["mode"], option.mode)

    def test_affix_parts_splits_by_the_declared_mode(self):
        cases = [
            ({"text": "hero_", "mode": "prefix"}, ("hero_", "")),
            ({"text": "hero_", "mode": "suffix"}, ("", "hero_")),
            ({"text": "_hero", "mode": "auto"}, ("", "_hero")),
            ({"text": "hero_", "mode": "auto"}, ("hero_", "")),
            ({"text": "", "mode": "prefix"}, ("", "")),
            ("hero_", ("hero_", "")),
            (None, ("", "")),
        ]
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(KindFactory.affix_parts(value), expected)

    def test_renders_as_its_spelling_not_a_dict_repr(self):
        """A template substituting ``__KEY__`` must not see ``{'text': ...}``."""
        spec = AttributeSpec(key="affix", kind="affix", default="")
        rendered = Parameters.render_context(
            {"affix": {"text": "hero_", "mode": "prefix"}},
            {"affix": spec},
            formatter=Formatters.cli_raw,
        )
        self.assertEqual(rendered["affix"], "hero_")

    def test_the_picker_lands_INSIDE_the_row_not_floating_over_it(self):
        """The option box replaces the field in its PARENT layout.

        Built as a bare QLineEdit, the wrap ran while the field was still
        outside any layout (the row builder adds it afterwards), so the
        container floated over the row and every row-level operation missed
        it -- graying the row left the mode and clear icons live beside a
        disabled value. Composite, like ``path``, the field is laid out
        before the wrap.
        """
        row = QtWidgets.QWidget()
        QtWidgets.QHBoxLayout(row)
        widget = self._widget()
        row.layout().addWidget(widget)

        buttons = widget.findChildren(QtWidgets.QPushButton)
        self.assertTrue(buttons, "the affix picker built no buttons")
        for button in buttons:
            with self.subTest(button=button.objectName()):
                self.assertTrue(
                    widget.isAncestorOf(button),
                    "the option box floated outside the kind widget",
                )

    def test_disabling_the_row_widget_takes_the_picker_with_it(self):
        """What ``set_param_enabled`` walks is the row; the icons ride along."""
        widget = self._widget()
        widget.setEnabled(False)
        for button in widget.findChildren(QtWidgets.QPushButton):
            with self.subTest(button=button.objectName()):
                self.assertFalse(button.isEnabled())

    def test_the_value_bearing_child_is_named_for_preset_capture(self):
        """A widget with an empty objectName is skipped by preset capture."""
        self.assertEqual(self._widget()._line_edit.objectName(), "affix")

    def test_a_scalar_kind_is_unchanged_by_the_literal_hook(self):
        spec = AttributeSpec(key="n", kind="int", default=0)
        self.assertEqual(KindFactory.to_literal(spec, 7), 7)


class _ShowableUi(QtCore.QObject):
    """Stand-in for a panel root carrying uitk ``MainWindow``'s show signal."""

    on_show = QtCore.Signal()


def _bare_slot(params_module=None):
    """An unconstructed slot whose ``params_module`` is a stand-in registry.

    ``ParamPanelSlots.params_module`` is an abstract property; a subclass
    supplies it, so a test that exercises registry-reading machinery has to as
    well (a class attribute shadows the property, exactly as a real subclass's
    override does).
    """
    cls = type("_StubSlots", (ParamPanelSlots,), {"params_module": params_module})
    return cls.__new__(cls)


class TestParamEnablement(BaseTestCase):
    """``set_param_enabled`` -- gray a row whose relevance is session state.

    Distinct from visibility (which answers "does this template use the
    knob?"): the row stays on screen so the user can see the value that
    *would* apply, and the reason it currently doesn't.
    """

    def _slot_with_row(self):
        slot = _bare_slot()
        row = QtWidgets.QWidget()
        hbox = QtWidgets.QHBoxLayout(row)
        label = QtWidgets.QLabel("Source Suffix:", row)
        widget = KindFactory.make_widget(
            AttributeSpec(key="sfx", kind="choice", default="a", choices=["a", "b"]),
            row,
        )
        hbox.addWidget(label)
        hbox.addWidget(widget)
        slot._param_rows = {"sfx": row}
        slot._param_widgets = {"sfx": widget}
        return slot, row, label, widget

    def test_disable_greys_children_and_puts_reason_on_the_row(self):
        slot, row, label, widget = self._slot_with_row()
        was_hidden = row.isHidden()
        slot.set_param_enabled("sfx", False, "superseded by the explicit set")

        # Children disabled; the ROW stays enabled so it still receives the
        # hover a disabled child ignores -- Qt delivers no tooltip event to a
        # disabled widget, so the reason has to live on the parent.
        self.assertFalse(label.isEnabled())
        self.assertFalse(widget.isEnabled())
        self.assertTrue(row.isEnabled())
        self.assertEqual(row.toolTip(), "superseded by the explicit set")
        # Grayed, never hidden: enablement must not touch visibility (that
        # belongs to _refresh_param_visibility), so the value stays readable.
        self.assertIs(row.isHidden(), was_hidden)

    def test_re_enable_clears_the_reason(self):
        slot, row, label, widget = self._slot_with_row()
        slot.set_param_enabled("sfx", False, "because")
        slot.set_param_enabled("sfx", True)
        self.assertTrue(label.isEnabled())
        self.assertTrue(widget.isEnabled())
        self.assertEqual(row.toolTip(), "")

    def test_unknown_key_is_ignored(self):
        slot, _row, _label, _widget = self._slot_with_row()
        slot.set_param_enabled("not_registered", False, "x")  # must not raise

    def test_disabled_row_still_reports_its_value(self):
        """A greyed row is inert, not excluded -- ``collect_param_values``
        still reports it, so the send params keep their full shape."""
        slot, _row, _label, _widget = self._slot_with_row()
        slot.set_param_enabled("sfx", False, "because")
        self.assertEqual(slot.collect_param_values(), {"sfx": "a"})

    def test_refresh_hook_does_nothing_without_declared_supersessions(self):
        slot, _row, _label, widget = self._slot_with_row()
        slot.PARAM_SUPERSESSIONS = ()
        self.assertIsNone(slot._refresh_param_enablement())
        self.assertTrue(widget.isEnabled())

    def test_panel_show_re_evaluates_enablement(self):
        """A reopened panel must not keep the PREVIOUS scene's rows locked out.

        The template-change trigger answers "does this template use the
        knob?"; the show answers "is it in effect in THIS scene?" -- session
        state can change entirely while the panel is closed.
        """
        slot, _row, _label, _widget = self._slot_with_row()
        slot.PARAM_SUPERSESSIONS = ()
        slot.ui = _ShowableUi()
        calls = []
        slot._refresh_param_enablement = lambda: calls.append(1)
        slot._wire_enablement_refresh()

        slot.ui.on_show.emit()
        slot.ui.on_show.emit()
        self.assertEqual(calls, [1, 1])

    def test_show_wiring_tolerates_a_ui_without_on_show(self):
        """Not every panel's root is a uitk MainWindow -- that's a no-op."""
        slot, _row, _label, _widget = self._slot_with_row()
        slot.PARAM_SUPERSESSIONS = ()
        slot.ui = QtWidgets.QWidget()
        slot._wire_enablement_refresh()  # must not raise


class TestParamSupersessions(BaseTestCase):
    """A parameter whose value takes other rows out of effect.

    Declared as data next to the parameters themselves, so two panels sharing
    one registry (the Maya and Blender halves of a bridge) gray the same rows
    without either restating the rule.
    """

    REASON = "Auto is on; this is inactive."

    def _slot(self, declared_on_registry=True):
        supersessions = (("AUTO", ("VALUE",), self.REASON),)
        registry = type(
            "_Registry",
            (),
            {"SUPERSESSIONS": supersessions} if declared_on_registry else {},
        )
        slot = _bare_slot(registry)
        if not declared_on_registry:
            slot.PARAM_SUPERSESSIONS = supersessions

        rows, widgets = {}, {}
        for key, spec in (
            ("AUTO", AttributeSpec(key="AUTO", kind="bool", default=False)),
            ("VALUE", AttributeSpec(key="VALUE", kind="float", default=0.02)),
        ):
            row = QtWidgets.QWidget()
            hbox = QtWidgets.QHBoxLayout(row)
            widget = KindFactory.make_widget(spec, row)
            hbox.addWidget(widget)
            rows[key], widgets[key] = row, widget
        slot._param_rows, slot._param_widgets = rows, widgets
        return slot

    def test_registry_declaration_greys_the_governed_row(self):
        slot = self._slot()
        slot._write_param("AUTO", True)
        slot._refresh_param_enablement()
        self.assertFalse(slot._param_widgets["VALUE"].isEnabled())
        self.assertEqual(slot._param_rows["VALUE"].toolTip(), self.REASON)

    def test_turning_the_trigger_off_re_enables_and_clears_the_reason(self):
        slot = self._slot()
        slot._write_param("AUTO", True)
        slot._refresh_param_enablement()
        slot._write_param("AUTO", False)
        slot._refresh_param_enablement()
        self.assertTrue(slot._param_widgets["VALUE"].isEnabled())
        self.assertEqual(slot._param_rows["VALUE"].toolTip(), "")

    def test_class_attr_is_the_fallback_when_the_registry_declares_none(self):
        slot = self._slot(declared_on_registry=False)
        slot._write_param("AUTO", True)
        slot._refresh_param_enablement()
        self.assertFalse(slot._param_widgets["VALUE"].isEnabled())

    def test_editing_the_trigger_refreshes_without_waiting_for_a_show(self):
        """The governed row must go inert on the click, not on the next open."""
        slot = self._slot()
        slot.ui = _ShowableUi()
        slot._wire_enablement_refresh()
        slot._write_param("AUTO", True)  # fires the widget's change signal
        self.assertFalse(slot._param_widgets["VALUE"].isEnabled())


class TestFloatPlaces(QtBaseTestCase):
    """A float row's places: 0 is a number a spec may state, and none stated is 4."""

    def _places(self, **stated):
        spec = AttributeSpec(key="VALUE", kind="float", default=3.0, **stated)
        return self.track_widget(KindFactory.make_widget(spec, None)).decimals()

    def test_a_stated_zero_is_kept(self):
        self.assertEqual(self._places(decimals=0), 0)
        self.assertEqual(self._places(decimals=2), 2)
        self.assertEqual(self._places(), 4)
        self.assertEqual(self._places(decimals=None), 4)

    def test_a_script_gets_the_places_the_row_shows(self):
        def written(value, **stated):
            spec = AttributeSpec(key="VALUE", kind="float", **stated)
            return Formatters.python_literal(spec, value)

        self.assertEqual(written(100.0, decimals=0), "100")
        self.assertEqual(written(0.0, decimals=0), "0")
        self.assertEqual(written(100.0, decimals=2), "100")
        self.assertEqual(written(0.25), "0.25")


class TestLiveParamTooltips(BaseTestCase):
    """``live_param_tooltips`` -- a row whose tooltip is recomputed on hover.

    ``format_param_tooltip`` runs once at build time, so a row describing
    session state (a scene set the user defines from a selection) would
    describe the state the panel opened on -- exactly the case being checked.
    """

    def _built(self, providers):
        params = {
            "SET": AttributeSpec(key="SET", label="Bake Source", kind="str", default="")
        }
        slot = _bare_slot(type("_Registry", (), {"PARAMS": params}))
        slot._param_widgets, slot._param_rows = {}, {}
        slot._param_labels = {}
        slot._param_section, slot._section_separators = {}, {}
        slot.sb = Switchboard()
        slot.live_param_tooltips = lambda: providers

        slot.ui = QtWidgets.QWidget()
        slot.ui.grp_process = QtWidgets.QGroupBox(slot.ui)
        QtWidgets.QVBoxLayout(slot.ui.grp_process)
        slot.ui.b000 = QtWidgets.QPushButton(slot.ui.grp_process)
        slot.ui.grp_process.layout().addWidget(slot.ui.b000)

        slot._build_param_widgets()
        slot._bind_live_param_tooltips()
        return slot

    @staticmethod
    def _hover(widget):
        """Deliver the ToolTip event Qt sends just before it paints the popup."""
        QtWidgets.QApplication.sendEvent(
            widget,
            QtGui.QHelpEvent(
                QtCore.QEvent.ToolTip, QtCore.QPoint(0, 0), QtCore.QPoint(0, 0)
            ),
        )

    def test_provider_refreshes_the_control_on_every_hover(self):
        state = {"n": 0}

        def provider():
            state["n"] += 1
            return f"stored: {state['n']}"

        slot = self._built({"SET": provider})
        widget = slot._param_widgets["SET"]
        self._hover(widget)
        self.assertEqual(widget.toolTip(), "stored: 1")
        self._hover(widget)
        self.assertEqual(widget.toolTip(), "stored: 2")

    def test_the_row_label_is_a_hover_target_too(self):
        """The caption is the row's identity, so it answers for the row.

        (An ``action`` row's buttons keep their own per-choice tips; they
        pick up live state through ``live_param_tooltip_blocks`` instead.)
        """
        slot = self._built({"SET": lambda: "live"})
        label = slot._param_labels["SET"]
        self._hover(label)
        self.assertEqual(label.toolTip(), "live")

    def test_unknown_keys_are_ignored(self):
        """A shared base may offer a row only some of its panels register."""
        slot = self._built({"NOT_A_PARAM": lambda: "x"})  # must not raise
        self.assertNotIn("NOT_A_PARAM", slot._param_widgets)

    def test_default_hook_is_empty_so_rows_keep_their_static_tooltip(self):
        slot = self._built({})
        widget = slot._param_widgets["SET"]
        before = widget.toolTip()
        self._hover(widget)
        self.assertEqual(widget.toolTip(), before)


class TestLiveParamTooltipBlocks(BaseTestCase):
    """``live_param_tooltip_blocks`` -- live state APPENDED to a row's own tips.

    The whole-tooltip hook is wrong for an ``action`` row: replacing three
    per-choice descriptions ("what does Clear do?") with one row-level string
    is a bad trade, and the buttons are exactly where the user is standing
    when they wonder what the row currently holds.
    """

    CHOICES = [
        # A multi-line tip: the base has line breaks the appended block
        # would collapse if it were not promoted to HTML first.
        ("Set From Selection", "do_set", "capture the selection\nfrom the viewport"),
        ("Clear", "do_clear", "forget it", "clear"),
    ]

    def _built(self, providers, kind="action"):
        params = {
            "SET": AttributeSpec(
                key="SET",
                label="Bake Source",
                kind=kind,
                tooltip="the scene set",
                choices=self.CHOICES if kind == "action" else None,
            )
        }
        slot = _bare_slot(type("_Registry", (), {"PARAMS": params}))
        slot._param_widgets, slot._param_rows = {}, {}
        slot._param_labels = {}
        slot._param_section, slot._section_separators = {}, {}
        slot.sb = Switchboard()
        slot.live_param_tooltip_blocks = lambda: providers

        slot.ui = QtWidgets.QWidget()
        slot.ui.grp_process = QtWidgets.QGroupBox(slot.ui)
        QtWidgets.QVBoxLayout(slot.ui.grp_process)
        slot.ui.b000 = QtWidgets.QPushButton(slot.ui.grp_process)
        slot.ui.grp_process.layout().addWidget(slot.ui.b000)

        slot._build_param_widgets()
        slot._bind_live_param_tooltips()
        return slot

    def test_every_hover_target_gains_the_block(self):
        slot = self._built({"SET": lambda: "<i>2 stored</i>"})
        widget = slot._param_widgets["SET"]
        targets = [
            widget,
            slot._param_labels["SET"],
            *widget._action_buttons.values(),
        ]
        for target in targets:
            with self.subTest(target=type(target).__name__):
                TestLiveParamTooltips._hover(target)
                self.assertIn("2 stored", target.toolTip())

    def test_each_button_keeps_its_own_description(self):
        """The block is appended -- it does not replace what the click does."""
        slot = self._built({"SET": lambda: "<i>live</i>"})
        buttons = slot._param_widgets["SET"]._action_buttons
        TestLiveParamTooltips._hover(buttons["do_set"])
        TestLiveParamTooltips._hover(buttons["do_clear"])
        self.assertIn("capture the selection", buttons["do_set"].toolTip())
        self.assertIn("forget it", buttons["do_clear"].toolTip())
        self.assertNotIn("forget it", buttons["do_set"].toolTip())

    def test_a_plain_text_button_tip_keeps_its_line_breaks(self):
        """Qt renders a tooltip as rich text once it holds a tag, so a plain
        base would silently lose every newline the appended block gave it."""
        slot = self._built({"SET": lambda: "<i>live</i>"})
        button = slot._param_widgets["SET"]._action_buttons["do_set"]
        TestLiveParamTooltips._hover(button)
        self.assertIn("capture the selection<br>from the viewport", button.toolTip())

    def test_rebinding_does_not_stack_the_block(self):
        """The tooltip surface writes its computed text back onto the widget.

        So a second bind that read ``toolTip()`` for its base would fold the
        previous live block in and render two copies -- and grow one more per
        rebind. Measured before the fix: two hovers, two lists.
        """
        slot = self._built({"SET": lambda: "<i>LIVE</i>"})
        button = slot._param_widgets["SET"]._action_buttons["do_set"]
        TestLiveParamTooltips._hover(button)
        self.assertEqual(button.toolTip().count("LIVE"), 1)
        slot._bind_live_param_tooltips()
        TestLiveParamTooltips._hover(button)
        self.assertEqual(button.toolTip().count("LIVE"), 1)
        self.assertIn("capture the selection", button.toolTip())

    def test_a_less_than_sign_is_not_mistaken_for_markup(self):
        """``"<" in text`` would pass a comparison through unescaped, and Qt
        would swallow everything after it as an unclosed tag."""
        slot = self._built({"SET": lambda: "<i>LIVE</i>"})
        self.assertEqual(
            slot._as_tooltip_html("width < height"),
            "<p style='margin:0'>width &lt; height</p>",
        )
        self.assertEqual(
            slot._as_tooltip_html("<b>already rich</b>"), "<b>already rich</b>"
        )

    def test_a_value_row_gets_the_block_under_its_formatted_help(self):
        slot = self._built({"SET": lambda: "<i>live</i>"}, kind="str")
        widget = slot._param_widgets["SET"]
        TestLiveParamTooltips._hover(widget)
        text = widget.toolTip()
        self.assertIn("the scene set", text)
        self.assertLess(text.index("the scene set"), text.index("live"))

    def test_unknown_keys_are_ignored(self):
        slot = self._built({"NOT_A_PARAM": lambda: "x"})  # must not raise
        self.assertNotIn("NOT_A_PARAM", slot._param_widgets)

    def test_default_hook_is_empty(self):
        slot = self._built({})
        button = slot._param_widgets["SET"]._action_buttons["do_set"]
        before = button.toolTip()
        TestLiveParamTooltips._hover(button)
        self.assertEqual(button.toolTip(), before)


def _built_rows(params, state=None, **attrs):
    """A bare slot whose parameter group is built from *params* over a stub ui
    -- with *state* as the window's custom store, and *attrs* set first."""
    slot = _bare_slot(type("_Registry", (), {"PARAMS": params}))
    for name, value in attrs.items():
        setattr(slot, name, value)
    slot._param_widgets, slot._param_rows = {}, {}
    slot._param_labels = {}
    slot._param_section, slot._section_separators = {}, {}

    slot.ui = QtWidgets.QWidget()
    if state is not None:
        slot.ui.state = state
    slot.ui.grp_process = QtWidgets.QGroupBox(slot.ui)
    QtWidgets.QVBoxLayout(slot.ui.grp_process)
    slot.ui.b000 = QtWidgets.QPushButton(slot.ui.grp_process)
    slot.ui.grp_process.layout().addWidget(slot.ui.b000)

    slot._build_param_widgets()
    return slot


class TestOneLabelColumn(BaseTestCase):
    """Every row's value starts at one x: the widest row label sets the column.

    Each label used to size itself past the floor, so a panel whose labels ran
    longer than :attr:`LABEL_MIN_WIDTH` read as a ragged staircase (the WebXR
    preview's Textures rows started their values at four different x).
    """

    def _specs(self):
        return {
            "SHORT": AttributeSpec(key="SHORT", label="Size", kind="int", default=1),
            "LONG": AttributeSpec(
                key="LONG",
                label="A Considerably Longer Row Label",
                kind="int",
                default=1,
            ),
            "AUTO": AttributeSpec(
                key="AUTO", label="Auto", kind="bool", default=False, inline=True
            ),
        }

    def test_row_labels_share_the_widest_labels_width(self):
        slot = _built_rows(self._specs())
        short, long = slot._param_labels["SHORT"], slot._param_labels["LONG"]
        self.assertGreater(long.sizeHint().width(), ParamPanelSlots.LABEL_MIN_WIDTH)
        self.assertEqual(short.minimumWidth(), long.minimumWidth())
        self.assertGreaterEqual(long.minimumWidth(), long.sizeHint().width())

    def test_an_inline_label_stays_a_suffix(self):
        slot = _built_rows(self._specs())
        self.assertEqual(slot._param_labels["AUTO"].minimumWidth(), 0)

    def test_a_row_a_subclass_adds_afterwards_lines_up(self):
        """The fitted width is the instance's LABEL_MIN_WIDTH, which is what
        the panels' own rows (Model File, Project Name) are built with."""
        slot = _built_rows(self._specs())
        self.assertGreater(slot.LABEL_MIN_WIDTH, ParamPanelSlots.LABEL_MIN_WIDTH)
        self.assertEqual(
            slot.LABEL_MIN_WIDTH, slot._param_labels["LONG"].minimumWidth()
        )
        self.assertEqual(ParamPanelSlots.LABEL_MIN_WIDTH, 90, "the class floor stays")

    def test_short_labels_keep_the_floor(self):
        slot = _built_rows({"A": AttributeSpec(key="A", label="A", kind="int")})
        self.assertEqual(slot._param_labels["A"].minimumWidth(), 90)

    def test_a_row_of_the_panels_own_is_built_as_the_parameter_rows_are(self):
        """``label_row``: its label in the column, its field filling the rest,
        its buttons after it."""
        slot = _built_rows(self._specs())
        pressed = []
        row = slot.label_row("Model File:")
        edit = row.add_line("(pick one)", "What it is.", "a.fbx")
        button = row.add_button("...", lambda *_: pressed.append(1))

        self.assertIs(row.widget.parent(), slot.ui.grp_process)
        self.assertEqual(row.label.text(), "Model File:")
        self.assertEqual(row.label.minimumWidth(), slot.LABEL_MIN_WIDTH)
        layout = row.widget.layout()
        from uitk.widgets._layout_items import _LayoutItems

        self.assertEqual(_LayoutItems.widgets(layout), [row.label, edit, button])
        self.assertEqual([layout.stretch(i) for i in range(3)], [0, 1, 0])
        self.assertEqual(
            (edit.text(), edit.placeholderText(), edit.toolTip()),
            ("a.fbx", "(pick one)", "What it is."),
        )
        button.click()
        self.assertEqual(pressed, [1])


class _CustomStore:
    """The window's ``save_custom`` / ``load_custom`` pair, in memory."""

    def __init__(self):
        self.saved = {}

    def save_custom(self, key, value):
        self.saved[key] = value

    def load_custom(self, key, default=None):
        return self.saved.get(key, default)


class TestFoldableSections(BaseTestCase):
    """A section's titled divider folds its rows, and the fold is remembered.

    A panel is a stack of sections most of which are set once; folding the
    ones not being worked on keeps the window to what is. Folding is the
    user's, relevance the panel's: a row the panel hides stays hidden when its
    section opens, and a folded section keeps its rows down across a refresh.
    """

    def _specs(self):
        return {
            key: AttributeSpec(key=key, kind="int", default=0, section=section)
            for key, section in (("A", "One"), ("B", "One"), ("C", "Two"))
        }

    def _hidden(self, slot):
        return {key for key, row in slot._param_rows.items() if row.isHidden()}

    def test_a_section_header_folds_its_rows(self):
        """Clicked on its caption, as a user does: the label lets it through."""
        from qtpy.QtTest import QTest

        slot = _built_rows(self._specs())
        header = slot._section_separators["One"]
        self.assertTrue(header.isCheckable())
        self.assertTrue(header.isChecked(), "sections open by default")
        caption = header._title_label.geometry().center()
        QTest.mouseClick(header, QtCore.Qt.LeftButton, pos=caption)
        self.assertEqual(self._hidden(slot), {"A", "B"})
        self.assertTrue(
            slot._param_rows["A"].property(FieldVisibility.HIDDEN_PROPERTY),
            "folded as a field, so a re-showing container leaves it down",
        )
        QTest.mouseClick(header, QtCore.Qt.LeftButton, pos=caption)
        self.assertEqual(self._hidden(slot), set())

    def test_a_row_the_panel_hides_stays_hidden_when_its_section_opens(self):
        slot = _built_rows(self._specs())
        slot._relevant_param_keys = lambda: {"A", "C"}
        slot._refresh_param_visibility()
        header = slot._section_separators["One"]
        header.setChecked(False)
        header.setChecked(True)
        self.assertEqual(self._hidden(slot), {"B"})

    def test_a_folded_section_stays_folded_across_a_refresh(self):
        slot = _built_rows(self._specs())
        slot._section_separators["One"].setChecked(False)
        slot._relevant_param_keys = lambda: {"A", "B"}
        slot._refresh_param_visibility()
        self.assertEqual(self._hidden(slot), {"A", "B", "C"})
        self.assertFalse(
            slot._section_separators["One"].isHidden(), "its header reopens it"
        )

    def test_the_fold_survives_the_next_session(self):
        store = _CustomStore()
        first = _built_rows(self._specs(), state=store)
        first._section_separators["One"].setChecked(False)
        reopened = _built_rows(self._specs(), state=store)
        self.assertFalse(reopened._section_separators["One"].isChecked())
        self.assertEqual(self._hidden(reopened), {"A", "B"})

    def test_a_panel_can_keep_plain_headers(self):
        slot = _built_rows(self._specs(), FOLDABLE_SECTIONS=False)
        self.assertFalse(slot._section_separators["One"].isCheckable())


class TestVisibilityRefreshOnlyWhenTheSetChanges(BaseTestCase):
    """A refresh that changes nothing does nothing.

    A re-show re-fits the window, and panels refresh off live edits (the
    WebXR preview's Source Files, per keystroke): re-applying the same rows
    snapped a height the user had dragged back on every character.
    """

    def test_an_unchanged_set_is_not_re_applied(self):
        slot = _built_rows(
            {k: AttributeSpec(key=k, kind="int", default=0) for k in ("A", "B")}
        )
        applied = []
        real = slot._param_fields.show
        slot._param_fields.show = lambda keys: (applied.append(set(keys)), real(keys))
        wanted = {"A", "B"}
        slot._relevant_param_keys = lambda: set(wanted)

        slot._refresh_param_visibility()  # the first one always applies
        slot._refresh_param_visibility()
        self.assertEqual(applied, [{"A", "B"}])

        wanted.discard("B")
        slot._refresh_param_visibility()
        self.assertEqual(applied, [{"A", "B"}, {"A"}])
        self.assertTrue(slot._param_rows["B"].isHidden())


class TestLogRedirectForASecondBridge(BaseTestCase):
    """``_redirect_log_to_panel(bridge)``: a panel that sends through a second
    bridge -- a host's engine, built after the panel -- routes that bridge's
    logger into the same pane its own engine logs to. Added: 2026-10-31 (the
    WebXR Preview and the Unity Workflow each hand-wrote it)."""

    def _panel(self, own):
        slot = _bare_slot()
        slot.sb = mock.MagicMock(name="switchboard")
        slot.ui = types.SimpleNamespace(txt000=object())
        slot.peek_bridge = lambda: own
        return slot

    def test_a_second_bridge_logs_to_the_pane(self):
        own, host = mock.MagicMock(name="own"), mock.MagicMock(name="host")
        slot = self._panel(own)
        slot._redirect_log_to_panel(host)
        host.logger.setup_logging_redirect.assert_called_once_with(slot.ui.txt000)
        own.logger.setup_logging_redirect.assert_not_called()

    def test_by_default_the_panels_own_engine(self):
        own = mock.MagicMock(name="own")
        slot = self._panel(own)
        slot._redirect_log_to_panel()
        own.logger.setup_logging_redirect.assert_called_once_with(slot.ui.txt000)

    def test_a_pane_gone_is_not_an_error(self):
        host = mock.MagicMock(name="host")
        host.logger.setup_logging_redirect.side_effect = RuntimeError("deleted")
        self._panel(None)._redirect_log_to_panel(host)  # no raise


class TestRowsAddedAfterTheBuild(BaseTestCase):
    """``add_param_rows``: a registry that grows after the panel is built.

    A host can hand a built panel an engine whose rows it declares (the Unity
    Workflow app's Current Scene source: the host's export rows), and the panel
    is built before the host gets the chance (``launch(show=False)``). The rows
    a grown registry gains are built where the registry puts them, and join the
    visibility, the folds, the values and the presets like the built ones.
    """

    def _spec(self, key, section="", **kwargs):
        return AttributeSpec(key=key, kind="int", default=0, section=section, **kwargs)

    def _grow(self, slot, params):
        type(slot).params_module = type("_Grown", (), {"PARAMS": params})
        # The stub ui has no template combo: every row is relevant.
        slot._relevant_param_keys = lambda: set(params)
        return slot.add_param_rows()

    def _order(self, slot):
        """The group's widgets, top to bottom, as row keys and ``[section]``s."""
        names = {id(row): key for key, row in slot._param_rows.items()}
        names.update(
            {id(sep): f"[{sec}]" for sec, sep in slot._section_separators.items()}
        )
        from uitk.widgets._layout_items import _LayoutItems

        layout = slot._param_group.layout()
        return [names.get(id(w)) for w in _LayoutItems.widgets(layout)]

    def test_new_rows_land_where_the_registry_puts_them(self):
        slot = _built_rows({"A": self._spec("A", "One"), "C": self._spec("C", "Two")})
        grown = {
            "A": self._spec("A", "One"),
            "A2": self._spec("A2", "One"),
            "B": self._spec("B", "New"),
            "C": self._spec("C", "Two"),
            "D": self._spec("D", "Last"),
        }
        self.assertEqual(self._grow(slot, grown), ["A2", "B", "D"])
        self.assertEqual(
            self._order(slot),
            ["[One]", "A", "A2", "[New]", "B", "[Two]", "C", "[Last]", "D"],
        )

    def test_a_second_call_adds_nothing(self):
        slot = _built_rows({"A": self._spec("A")})
        grown = {"A": self._spec("A"), "B": self._spec("B")}
        self.assertEqual(self._grow(slot, grown), ["B"])
        self.assertEqual(slot.add_param_rows(), [])

    def test_the_new_rows_are_values_like_the_others(self):
        slot = _built_rows({"A": self._spec("A")})
        self._grow(slot, {"A": self._spec("A"), "B": self._spec("B")})
        slot._write_param("B", 7)
        self.assertEqual(slot.collect_param_values(), {"A": 0, "B": 7})
        self.assertEqual(slot._param_widgets["B"].objectName(), "param_b")

    def test_the_panel_shows_and_hides_them_with_their_section(self):
        slot = _built_rows({"A": self._spec("A", "One")})
        self._grow(slot, {"A": self._spec("A", "One"), "B": self._spec("B", "New")})
        slot._relevant_param_keys = lambda: {"A"}
        slot._refresh_param_visibility()
        self.assertTrue(slot._param_rows["B"].isHidden())
        self.assertTrue(slot._section_separators["New"].isHidden())
        slot._relevant_param_keys = lambda: {"A", "B"}
        slot._refresh_param_visibility()
        self.assertFalse(slot._param_rows["B"].isHidden())

    def test_a_new_section_folds_and_keeps_its_fold(self):
        store = _CustomStore()
        slot = _built_rows({"A": self._spec("A", "One")}, state=store)
        grown = {"A": self._spec("A", "One"), "B": self._spec("B", "New")}
        self._grow(slot, grown)
        slot._section_separators["New"].setChecked(False)
        self.assertTrue(slot._param_rows["B"].isHidden())
        slot._section_separators["One"].setChecked(False)
        # Reopened: folding One while the panel knows no New keeps New's fold.
        again = _built_rows({"A": self._spec("A", "One")}, state=store)
        self.assertFalse(again._section_separators["One"].isChecked())
        self._grow(again, grown)
        self.assertFalse(again._section_separators["New"].isChecked())
        self.assertTrue(again._param_rows["B"].isHidden())

    def test_widget_state_presets_capture_the_new_rows(self):
        slot = _built_rows({"A": self._spec("A")})
        slot._presets_part.mgr = PresetManager.from_widgets(
            preset_dir=tempfile.mkdtemp(prefix="bridge_added_rows_"),
            widgets=list(slot._param_widgets.values()),
        )
        self.addCleanup(shutil.rmtree, slot._presets_part.mgr.preset_dir, True)
        self._grow(
            slot,
            {
                "A": self._spec("A"),
                "B": self._spec("B"),
                "LIVE": self._spec("LIVE", preset=False),
            },
        )
        managed = set(slot._preset_mgr._explicit_widgets)
        self.assertIn(slot._param_widgets["B"], managed)
        self.assertNotIn(slot._param_widgets["LIVE"], managed, "a live switch")


class TestInlineParamRows(BaseTestCase):
    """``AttributeSpec.inline`` -- a compact modifier beside the value it governs.

    An "Auto" toggle belongs next to the number it overrides, not on a row of
    its own two lines down. It still has to be a separately addressable row,
    or supersession (which grays the value while Auto is on) would gray the
    toggle with it and trap the user.
    """

    def _built(self, params):
        return _built_rows(params)

    @staticmethod
    def _specs(**overrides):
        return {
            "CAGE": AttributeSpec(
                key="CAGE", label="Cage Offset", kind="float", default=0.02
            ),
            "AUTO": AttributeSpec(
                key="AUTO",
                label="Auto",
                kind="bool",
                default=False,
                inline=True,
                **overrides,
            ),
        }

    def test_inline_widget_lands_in_the_previous_row(self):
        slot = self._built(self._specs())
        host = slot._param_rows["CAGE"]
        cell = slot._param_rows["AUTO"]
        self.assertIsNot(cell, host)
        self.assertIs(cell.parent(), host)
        self.assertIs(slot._param_widgets["AUTO"].parent(), cell)

    def test_the_inline_row_greys_independently_of_its_host(self):
        slot = self._built(self._specs())
        slot.set_param_enabled("CAGE", False, "Auto is on")
        self.assertFalse(slot._param_widgets["CAGE"].isEnabled())
        self.assertTrue(slot._param_widgets["AUTO"].isEnabled())

    def test_inline_values_are_collected_like_any_other(self):
        slot = self._built(self._specs())
        self.assertEqual(slot.collect_param_values(), {"CAGE": 0.02, "AUTO": False})

    def test_a_leading_inline_spec_still_gets_its_own_row(self):
        """Nothing to attach to -- it must not be dropped."""
        params = {
            "AUTO": AttributeSpec(key="AUTO", kind="bool", default=False, inline=True),
            "CAGE": AttributeSpec(key="CAGE", kind="float", default=0.02),
        }
        slot = self._built(params)
        self.assertIsNot(slot._param_rows["AUTO"], slot._param_rows["CAGE"])
        self.assertIn("AUTO", slot._param_widgets)

    def test_a_section_opener_is_never_inlined_into_the_row_above(self):
        """A titled divider must not be followed by a row that starts on the
        previous section's line."""
        params = {
            "CAGE": AttributeSpec(key="CAGE", kind="float", default=0.02),
            "AUTO": AttributeSpec(
                key="AUTO", kind="bool", default=False, inline=True, section="Look-dev"
            ),
        }
        slot = self._built(params)
        self.assertIsNot(slot._param_rows["AUTO"], slot._param_rows["CAGE"])
        self.assertIsNot(slot._param_rows["AUTO"].parent(), slot._param_rows["CAGE"])


class TestCheckListKind(BaseTestCase):
    """The ``check_list`` kind -- multi-pick over a fixed entry set.

    The plural counterpart to ``choice``: a checkable row per entry, reading
    back the list of checked VALUES. Entries can arrive at build time or be
    pushed in later via ``set_choices`` (the dynamic-parameter path a panel
    uses for runtime-discovered sets, e.g. scripts found in a target project).
    """

    CHOICES = [("Audio Event", "audio_event"), ("Shot Metadata", "shot_metadata")]

    def _widget(self, **kwargs):
        return KindFactory.make_widget(
            AttributeSpec(key="scripts", kind="check_list", **kwargs)
        )

    def test_default_checks_the_listed_values(self):
        w = self._widget(choices=self.CHOICES, default=["shot_metadata"])
        self.assertEqual(
            [w.item(i).text() for i in range(w.count())],
            ["Audio Event", "Shot Metadata"],
        )
        self.assertEqual(KindFactory.read_value(w), ["shot_metadata"])

    def test_read_write_round_trip(self):
        w = self._widget(choices=self.CHOICES, default=[])
        self.assertEqual(KindFactory.read_value(w), [])
        KindFactory.set_value(w, ["audio_event", "shot_metadata"])
        self.assertEqual(KindFactory.read_value(w), ["audio_event", "shot_metadata"])
        # Writing a value that isn't listed leaves nothing checked (rather
        # than inventing a row for it).
        KindFactory.set_value(w, ["nope"])
        self.assertEqual(KindFactory.read_value(w), [])

    def test_a_scalar_value_is_one_entry_not_its_characters(self):
        """A preset / CLI overlay carrying a bare string must check that entry
        -- iterating the string would check nothing and never say why."""
        w = self._widget(choices=self.CHOICES, default=[])
        KindFactory.set_value(w, "shot_metadata")
        self.assertEqual(KindFactory.read_value(w), ["shot_metadata"])
        KindFactory.set_value(w, None)
        self.assertEqual(KindFactory.read_value(w), [])

    def test_set_choices_fills_a_runtime_populated_row(self):
        # The registry spec declares the kind with NO entries; the panel pushes
        # the discovered set in at init.
        w = self._widget(choices=[], default=[])
        self.assertEqual(w.count(), 0)
        KindFactory.set_choices(w, self.CHOICES)
        self.assertEqual(w.count(), 2)
        KindFactory.set_value(w, ["audio_event"])
        self.assertEqual(KindFactory.read_value(w), ["audio_event"])

    def test_a_squeezed_layout_still_shows_every_label_whole(self):
        """A list's own size hint is a fixed guess, so a layout squeezing the
        row clipped its labels ("Secti...", "Desc..." -- the Shot Manifest's
        Export preview, 2026-10-11): its minimum width is its longest label."""
        from qtpy import QtWidgets

        host = QtWidgets.QWidget()
        self.addCleanup(host.deleteLater)
        form = QtWidgets.QFormLayout(host)
        w = self._widget(
            choices=[("A Long Column Label", "a"), ("Description", "b")],
            default=["a"],
        )
        form.addRow("Columns", w)
        splitter = QtWidgets.QSplitter()
        self.addCleanup(splitter.deleteLater)
        splitter.addWidget(host)
        splitter.addWidget(QtWidgets.QTextEdit())
        splitter.setSizes([1, 900])  # the rows given as little as they allow
        splitter.resize(1000, 300)
        splitter.show()
        QtWidgets.QApplication.processEvents()
        self.assertGreaterEqual(w.viewport().width(), w.sizeHintForColumn(0))

    def test_set_choices_preserves_surviving_checks(self):
        """A refill must not silently re-check (or drop) what the user chose --
        entries that come back keep their state, ones that don't are gone."""
        w = self._widget(choices=self.CHOICES, default=["audio_event"])
        KindFactory.set_choices(
            w, [("Audio Event", "audio_event"), ("Shadow Plane", "shadow_plane")]
        )
        self.assertEqual(KindFactory.read_value(w), ["audio_event"])

    def test_bulk_toggles_are_wired_to_a_context_menu(self):
        """Check All / Uncheck All -- the row has no space for buttons, so the
        bulk toggles live on the right-click menu."""
        from qtpy import QtCore

        from uitk.bridge.spec import _KindFactoryInternal as internal

        w = self._widget(choices=self.CHOICES, default=[])
        self.assertEqual(w.contextMenuPolicy(), QtCore.Qt.CustomContextMenu)
        internal._set_all_checked(w, True)
        self.assertEqual(KindFactory.read_value(w), ["audio_event", "shot_metadata"])
        internal._set_all_checked(w, False)
        self.assertEqual(KindFactory.read_value(w), [])

    def test_a_change_after_a_blocked_write_is_still_announced(self):
        """A preset load, a model refresh or ``KindFactory.set_value`` under a
        block writes the row with its signals blocked. What the row last
        announced did not follow that write, so the user putting it back to
        the set it held before announced nothing: not saved, no slot.
        Fixed: 2026-10-04
        """
        from qtpy import QtCore

        w = self._widget(choices=self.CHOICES, default=[])
        heard = []
        w.checkedChanged.connect(heard.append)
        blocked = w.blockSignals(True)
        KindFactory.set_value(w, ["audio_event"])
        w.blockSignals(blocked)
        self.assertEqual(heard, [])
        w.item(0).setCheckState(QtCore.Qt.Unchecked)  # the user, back to []
        self.assertEqual(heard, [[]])

    def test_a_write_a_refill_or_a_bulk_toggle_is_one_change(self):
        """Each row's write was announced on its own: a two-entry write as two
        changes, a refill as the empty set its clear left and then each
        partial set on the way back -- every one a save and a slot call.
        Fixed: 2026-10-04
        """
        from uitk.bridge.spec import _KindFactoryInternal as internal

        w = self._widget(choices=self.CHOICES, default=[])
        heard = []
        w.checkedChanged.connect(heard.append)
        KindFactory.set_value(w, ["audio_event", "shot_metadata"])
        self.assertEqual(heard, [["audio_event", "shot_metadata"]])
        KindFactory.set_choices(
            w, [("Audio Event", "audio_event"), ("Shadow Plane", "shadow_plane")]
        )
        self.assertEqual(heard[1:], [["audio_event"]], "the end state, not the steps")
        internal._set_all_checked(w, True)
        internal._set_all_checked(w, False)
        self.assertEqual(heard[2:], [["audio_event", "shadow_plane"], []])
        KindFactory.set_choices(w, list(self.CHOICES))
        self.assertEqual(heard[4:], [], "nothing checked before or after")

    def test_row_height_follows_the_entry_count(self):
        """Entries arrive at runtime, so a fixed height would either scroll a
        short list or leave dead space under a long one."""
        few = self._widget(choices=self.CHOICES[:1])
        many = self._widget(choices=[(f"Item {i}", i) for i in range(12)])
        self.assertEqual(few.minimumHeight(), few.maximumHeight())
        self.assertLess(few.height(), many.height())
        self.assertLessEqual(many.maximumHeight(), 140)  # capped, then scrolls

    def _shown(self, w):
        w.resize(240, 80)
        w.show()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        return w

    def _click(self, w, row, on_indicator=False):
        from qtpy import QtCore, QtTest

        rect = w.visualItemRect(w.item(row))
        x = rect.x() + (6 if on_indicator else rect.width() // 2)
        QtTest.QTest.mouseClick(
            w.viewport(), QtCore.Qt.LeftButton, pos=QtCore.QPoint(x, rect.center().y())
        )

    def test_clicking_the_label_toggles_the_row(self):
        """The whole row is the hit target, as a QCheckBox's label is -- a
        click on the text that silently does nothing reads as a dead widget."""
        w = self._shown(self._widget(choices=self.CHOICES, default=[]))
        self._click(w, 1)
        self.assertEqual(KindFactory.read_value(w), ["shot_metadata"])
        self._click(w, 1)
        self.assertEqual(KindFactory.read_value(w), [])

    def test_clicking_the_box_toggles_once(self):
        """The delegate's own indicator toggle must not stack with the row
        toggle -- a double flip would leave a box click doing nothing."""
        w = self._shown(self._widget(choices=self.CHOICES, default=[]))
        self._click(w, 0, on_indicator=True)
        self.assertEqual(KindFactory.read_value(w), ["audio_event"])

    def test_the_unchecked_box_is_visible_in_every_theme(self):
        """The dark theme draws borderless (``BORDER_W: 0px``) with the box
        filled the list's own color -- an unchecked row showed no box at all."""
        from qtpy import QtGui, QtWidgets

        from uitk.themes.style_sheet import StyleSheet

        for theme in ("light", "dark", "high-contrast"):
            with self.subTest(theme=theme):
                host = QtWidgets.QWidget()
                lay = QtWidgets.QVBoxLayout(host)
                w = self._widget(choices=self.CHOICES, default=[])
                lay.addWidget(w)
                StyleSheet().set(host, theme=theme)
                self._shown(host)
                QtWidgets.QApplication.processEvents()
                img = w.viewport().grab().toImage()
                rect = w.visualItemRect(w.item(0))
                ground = QtGui.QColor(img.pixel(rect.right() - 2, rect.center().y()))
                box = [
                    QtGui.QColor(img.pixel(x, y))
                    for x in range(rect.x(), rect.x() + 16)
                    for y in range(rect.y(), rect.bottom() + 1)
                ]
                contrast = max(abs(c.lightness() - ground.lightness()) for c in box)
                self.assertGreater(contrast, 40, f"no visible box in {theme}")

    def test_per_entry_tooltip_from_a_triple(self):
        w = self._widget(choices=[("Audio Event", "audio_event", "Plays clips.")])
        self.assertEqual(w.item(0).toolTip(), "Plays clips.")

    def test_bare_entries_read_back_as_their_label(self):
        w = self._widget(choices=["alpha", "beta"], default=["beta"])
        self.assertEqual(KindFactory.read_value(w), ["beta"])

    def test_set_choices_rejects_a_kind_without_entries(self):
        w = KindFactory.make_widget(AttributeSpec(key="name", kind="str"))
        with self.assertRaises(TypeError):
            KindFactory.set_choices(w, ["a", "b"])

    def test_choice_kind_repopulates_and_keeps_its_value(self):
        """Same runtime path for the singular kind (the Unity panels' version
        combo): refilling keeps the current selection when it survives."""
        w = KindFactory.make_widget(
            AttributeSpec(
                key="version", kind="choice", choices=[("Auto", "")], default=""
            )
        )
        KindFactory.set_choices(w, [("Auto", ""), ("6000.0.5f1", "6000.0.5f1")])
        KindFactory.set_value(w, "6000.0.5f1")
        KindFactory.set_choices(
            w,
            [("Auto", ""), ("6000.0.5f1", "6000.0.5f1"), ("2021.3.1f1", "2021.3.1f1")],
        )
        self.assertEqual(KindFactory.read_value(w), "6000.0.5f1")

    def test_a_choice_no_entry_carries_is_refused_not_dropped_silently(self):
        """A preset or overlay naming a choice the row no longer lists leaves the
        selection alone -- and says so: ``set_value`` answers False, which
        ``PresetManager.load`` counts as a misfit and reports once."""
        w = KindFactory.make_widget(
            AttributeSpec(
                key="mode",
                kind="choice",
                choices=[("Fast", "fast"), ("Best", "best")],
                default="fast",
            )
        )
        self.assertIs(KindFactory.set_value(w, "best"), True)
        self.assertEqual(KindFactory.read_value(w), "best")
        self.assertIs(KindFactory.set_value(w, "gone"), False)
        self.assertEqual(KindFactory.read_value(w), "best")
        self.assertIs(KindFactory.set_value(w, "Fast"), True)  # by label too
        self.assertEqual(KindFactory.read_value(w), "fast")

    def test_tall_kinds_escape_the_one_line_row_clamp(self):
        """A list-shaped row must not be squashed to the 19px input height the
        scalar params use."""
        self.assertIn("check_list", ParamPanelSlots.TALL_KINDS)


class TestEnsureOptionalPackage(unittest.TestCase):
    """`ensure_optional_package` — prompt-and-install for optional engines.

    A panel whose engine lives in an optional distribution (an engine's package
    behind its bridge) must offer to install it rather than dead-end. pip is never
    invoked here: the install hook is overridden, so these pin the decision
    logic, not the network.
    """

    class _Sb:
        """Stand-in for the Switchboard: prompts, and carries a logger.

        The real Switchboard has ``.logger`` — modeled here because
        ``ensure_optional_package`` logs through ``self.sb``, the slots class
        having no logger of its own until its bridge exists.
        """

        def __init__(self, answer):
            import logging

            self.answer = answer
            self.prompts = []
            self.logger = logging.getLogger("test_bridge_slots_sb")

        def message_box(self, text, *buttons, **kwargs):
            self.prompts.append((text, buttons))
            return self.answer

    class _Slots(ParamPanelSlots):
        def __init__(self, sb):
            import logging

            self.sb = sb
            self.installed = []
            self.logger = logging.getLogger("test_ensure_optional_package")

        def _install_optional_package(self, spec):
            self.installed.append(spec)

    def _make(self, answer):
        sb = self._Sb(answer)
        return sb, self._Slots(sb)

    def test_present_package_neither_prompts_nor_installs(self):
        sb, slots = self._make("Install")
        self.assertTrue(slots.ensure_optional_package("pythontk"))
        self.assertEqual(sb.prompts, [])
        self.assertEqual(slots.installed, [])

    def test_declined_install_returns_false_and_installs_nothing(self):
        sb, slots = self._make("Not Now")
        self.assertFalse(
            slots.ensure_optional_package("uitk-not-a-real-pkg", feature="Unity Bridge")
        )
        self.assertEqual(slots.installed, [])
        self.assertEqual(len(sb.prompts), 1)

    def test_prompt_names_the_feature_and_what_each_button_does(self):
        sb, slots = self._make("Not Now")
        slots.ensure_optional_package("uitk-not-a-real-pkg", feature="Unity Bridge")
        text, buttons = sb.prompts[0]
        self.assertIn("Unity Bridge", text)
        self.assertIn("uitk-not-a-real-pkg", text)
        self.assertEqual(buttons, ("Install", "Not Now"))

    def test_accepted_install_runs_then_reports_when_still_missing(self):
        sb, slots = self._make("Install")
        self.assertFalse(
            slots.ensure_optional_package("uitk-not-a-real-pkg", feature="Unity Bridge")
        )
        self.assertEqual(slots.installed, ["uitk-not-a-real-pkg"])
        # A second box tells the user it failed rather than failing silently.
        self.assertEqual(len(sb.prompts), 2)

    def test_import_name_may_differ_from_the_pip_spec(self):
        sb, slots = self._make("Not Now")
        # Probes the module, not the spec: a present module short-circuits.
        self.assertTrue(
            slots.ensure_optional_package("Pillow-not-real", import_name="pythontk")
        )
        self.assertEqual(sb.prompts, [])

    # ------------------------------------------------------------ version floor
    #
    # A pyproject extra (``engine = ["somepkg>=0.0.8"]``) only constrains a FRESH
    # install, so a session already carrying the older release imported fine and
    # then raised AttributeError on the API the caller came for. The floor rides
    # on the requirement string so the probe, the prompt and pip read one value.

    def test_requirement_splits_into_name_and_floor(self):
        split = OptionalPackageManager.split_requirement
        self.assertEqual(split("somepkg>=0.0.8"), ("somepkg", (0, 0, 8)))
        self.assertEqual(split("somepkg >= 0.0.8"), ("somepkg", (0, 0, 8)))
        # A bare name keeps the historical "any version will do" behavior.
        self.assertEqual(split("somepkg"), ("somepkg", None))
        # Extras / other markers are not part of the distribution name.
        self.assertEqual(split("hostpkg[engine]"), ("hostpkg", None))

    def test_version_tuple_orders_and_truncates_at_a_suffix(self):
        vt = OptionalPackageManager.version_tuple
        self.assertEqual(vt("0.0.8"), (0, 0, 8))
        self.assertLess(vt("0.0.7"), vt("0.0.8"))
        self.assertLess(vt("0.9.9"), vt("1.0.0"))
        # Truncating a pre-release errs toward "older" — the safe direction.
        self.assertEqual(vt("1.2.0rc1"), (1, 2, 0))
        # No version at all can never clear a floor.
        self.assertEqual(vt(""), ())
        self.assertLess(vt(""), (0, 0, 1))

    def test_probe_rejects_an_installed_but_too_old_package(self):
        """The whole point: importable is not the same as usable."""
        import pythontk as ptk

        real = ptk.__version__
        try:
            ptk.__version__ = "0.0.7"
            self.assertFalse(
                ParamPanelSlots.optional_package_available("pythontk>=0.0.8")
            )
            ptk.__version__ = "0.0.8"
            self.assertTrue(
                ParamPanelSlots.optional_package_available("pythontk>=0.0.8")
            )
            # Equal meets the floor; a bare spec ignores version entirely.
            ptk.__version__ = "0.0.9"
            self.assertTrue(
                ParamPanelSlots.optional_package_available("pythontk>=0.0.8")
            )
            ptk.__version__ = "0.0.1"
            self.assertTrue(ParamPanelSlots.optional_package_available("pythontk"))
        finally:
            ptk.__version__ = real

    def test_probe_rejects_a_package_declaring_no_version(self):
        """Unknowable is refused, matching "present but broken reads as
        unavailable" — a floor the caller asked for must be provable."""
        import pythontk as ptk

        real = ptk.__version__
        try:
            del ptk.__version__
            self.assertFalse(
                ParamPanelSlots.optional_package_available("pythontk>=0.0.1")
            )
            # ... but with no floor asked for, it is still available.
            self.assertTrue(ParamPanelSlots.optional_package_available("pythontk"))
        finally:
            ptk.__version__ = real

    def test_stale_package_offers_an_update_then_requires_a_restart(self):
        """An upgrade cannot take effect in-process: the old package is already
        in ``sys.modules`` and reloading it does not refresh the submodules its
        ``__init__`` re-imports from cache. So the method installs, says so, and
        returns False — the caller must not go on to use the new API."""
        import pythontk as ptk

        real = ptk.__version__
        sb, slots = self._make("Update")
        try:
            ptk.__version__ = "0.0.7"
            self.assertFalse(slots.ensure_optional_package("pythontk>=0.0.8"))
            # pip got the full constraint, so it can actually resolve the upgrade.
            self.assertEqual(slots.installed, ["pythontk>=0.0.8"])
            # Prompt says "update", not "install" — the user has it already.
            self.assertIn("update", sb.prompts[0][0].lower())
            # ... and the second box is the restart notice, not "could not install".
            self.assertIn("restart", sb.prompts[1][0].lower())
            self.assertNotIn("could not", sb.prompts[1][0].lower())
        finally:
            ptk.__version__ = real

    def test_absent_package_still_says_install_not_update(self):
        sb, slots = self._make("Not Now")
        slots.ensure_optional_package(
            "uitk-not-a-real-pkg>=1.0", feature="Unity Bridge"
        )
        self.assertIn("install", sb.prompts[0][0].lower())
        self.assertNotIn("older", sb.prompts[0][0].lower())

    def test_install_interpreter_is_never_a_dcc_host_binary(self):
        """pip must be driven by a real python, not maya.exe/blender.exe.

        The resolver returns None rather than the host when there is no sibling
        — driving pip through the host binary would hang it, so "no answer" is
        the correct answer.
        """
        exe = OptionalPackageManager.pip_python()
        if exe is not None:
            self.assertNotIn(
                Path(exe).name.lower(), ("maya.exe", "blender.exe", "3dsmax.exe")
            )

    def test_silent_probe_true_for_a_real_package(self):
        """``optional_package_available`` is the implicit-path probe: no
        dialogs, no installs — it is what ``make_bridge`` implementations use
        (they run from ``__init__`` via the log wiring, where a modal would be
        parented to a window that does not exist yet)."""
        self.assertTrue(ParamPanelSlots.optional_package_available("pythontk"))

    def test_silent_probe_false_for_a_missing_package(self):
        self.assertFalse(
            ParamPanelSlots.optional_package_available("uitk-not-a-real-pkg")
        )

    def test_silent_probe_rejects_a_namespace_shadow(self):
        """A bare repo/workspace folder on ``sys.path`` imports as an EMPTY
        namespace package (``__file__`` is None) — the live-Maya failure where
        ``_scripts/`` shadowed the real package one level down. The probe must
        read that as unavailable, not available-then-exploding in the bridge
        constructor."""
        import shutil
        import sys as _sys
        import tempfile

        tmp = tempfile.mkdtemp(prefix="uitk_nsp_probe_")
        try:
            # A folder with a nested real package, like a repo checkout:
            # tmp/uitk_fake_nsp_pkg/uitk_fake_nsp_pkg/__init__.py
            (Path(tmp) / "uitk_fake_nsp_pkg" / "uitk_fake_nsp_pkg").mkdir(parents=True)
            _sys.path.insert(0, tmp)
            try:
                self.assertFalse(
                    ParamPanelSlots.optional_package_available("uitk_fake_nsp_pkg")
                )
            finally:
                _sys.path.remove(tmp)
                _sys.modules.pop("uitk_fake_nsp_pkg", None)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_explicit_ensure_prompts_on_every_call(self):
        """``ensure_optional_package`` is for EXPLICIT user actions only (the
        panels' Manage Unity Scripts install), so each invocation re-asks —
        there is no decline memo, because no implicit path calls this anymore
        and an install action that silently no-ops is a dead click."""
        sb, slots = self._make("Not Now")
        self.assertFalse(slots.ensure_optional_package("uitk-not-a-real-pkg"))
        self.assertFalse(slots.ensure_optional_package("uitk-not-a-real-pkg"))
        self.assertEqual(len(sb.prompts), 2, "explicit action must re-ask")

    def test_logs_through_the_switchboard_not_a_slots_logger(self):
        """The base has no ``self.logger`` — a slots class gets one from its
        BRIDGE, which by definition does not exist yet here. Logging must go
        through ``self.sb`` or this raises AttributeError on the decline path.
        """

        class _NoLoggerSlots(ParamPanelSlots):
            def __init__(self, sb):
                self.sb = sb  # deliberately NO self.logger

            def _install_optional_package(self, spec):
                pass

        slots = _NoLoggerSlots(self._Sb("Not Now"))
        self.assertFalse(hasattr(slots, "logger"))
        # Must not raise.
        self.assertFalse(slots.ensure_optional_package("uitk-not-a-real-pkg"))

    def test_peek_bridge_absorbs_a_missing_engine(self):
        """``peek_bridge`` is the init-safe accessor: a panel whose optional
        engine is missing must still CONSTRUCT (log wiring and startup info run
        from ``__init__``), so absence comes back as None — never a raise, and
        never a dialog. Letting the raising ``bridge`` property reach the
        constructor took the panel down and stranded the modal it had opened."""

        class _NoEngineSlots(ParamPanelSlots):
            def __init__(self):
                self._bridge = None

            def make_bridge(self):
                return None

        self.assertIsNone(_NoEngineSlots().peek_bridge())

    def test_panel_log_reports_without_an_engine(self):
        """``panel_log`` must deliver a message while the bridge is missing —
        the Manage Unity Scripts status/install paths report from exactly that
        state. Falls back to the log widget + the Switchboard logger."""

        class _Txt:
            def __init__(self):
                self.lines = []

            def append(self, text):
                self.lines.append(text)

        class _Ui:
            def __init__(self):
                self.txt000 = _Txt()

        class _NoEngineSlots(ParamPanelSlots):
            def __init__(self, sb):
                self.sb = sb
                self.ui = _Ui()
                self._bridge = None

            def make_bridge(self):
                return None

        slots = _NoEngineSlots(self._Sb("Not Now"))
        slots.panel_log("engine missing", "error")
        self.assertEqual(slots.ui.txt000.lines, ["engine missing"])

    def test_declined_engine_raises_an_actionable_error_not_nonetype(self):
        """A declined optional install makes ``make_bridge`` return None.

        Every consumer reaches for ``self.bridge.logger``, so the property must
        convert that into one clear error rather than letting NoneType leak.
        """

        class _NoEngineSlots(ParamPanelSlots):
            def __init__(self):
                self._bridge = None

            def make_bridge(self):
                return None

        with self.assertRaises(RuntimeError) as ctx:
            _NoEngineSlots().bridge
        self.assertIn("unavailable", str(ctx.exception).lower())
        self.assertNotIn("nonetype", str(ctx.exception).lower())

    def test_install_refuses_rather_than_pipping_a_dcc_host(self):
        """A host with no sibling python must raise, never invoke pip.

        Regression guard: an earlier cut fell back to ``sys.executable``, which
        inside Maya IS ``maya.exe`` — the exact call the DCC-host guard exists
        to prevent, and it would hang the session.
        """
        import sys as _sys
        import tempfile
        from unittest.mock import patch

        tmp = tempfile.mkdtemp()
        lone_host = str(Path(tmp) / "maya.exe")
        Path(lone_host).write_text("")

        _, slots = self._make("Install")
        # Call the BASE implementation unbound, so the harness override that
        # stands in for pip elsewhere in this class is bypassed. The prefixes
        # are the host's too (a real session's always are): nothing to find.
        with (
            patch.object(_sys, "executable", lone_host),
            patch.object(_sys, "prefix", tmp),
            patch.object(_sys, "base_prefix", tmp),
            patch.object(_sys, "exec_prefix", tmp),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                OptionalPackageManager.default_install("anything")
        self.assertIn("sibling", str(ctx.exception).lower())


class TestSharedSpecs(BaseTestCase):
    """The specs uitk owns on behalf of every bridge (see Parameters).

    A spec that lives here exists so several bridges cannot drift apart on the
    same knob — which only holds if each caller gets its OWN object.
    """

    def test_carrier_vocabulary_is_pythontk_s_own(self):
        """Each carrier the choice offers is one of pythontk's CARRIER_EXTENSIONS,
        in its order -- the engine refuses any other spelling. A carrier only one
        bridge travels as (Maya and Blender's ``ma``) is no person's choice."""
        from pythontk import CARRIER_EXTENSIONS, CARRIER_PARAM
        from uitk.bridge import Parameters

        spec = Parameters.carrier_spec()
        self.assertEqual(spec.key, CARRIER_PARAM)
        self.assertEqual(spec.kind, "choice")
        offered = [value for _label, value in spec.choices]
        self.assertEqual(offered, [c for c in CARRIER_EXTENSIONS if c in offered])
        self.assertEqual(offered, ["fbx", "usd"])  # append-only: combos persist by index
        # FBX leads: it is the shipped default on every bridge (USD is opt-in
        # until its live passes close), and combos persist by INDEX.
        self.assertEqual(spec.default, "fbx")
        self.assertEqual(Parameters.carrier_spec(default="usd").default, "usd")

    def test_carrier_spec_is_distinct_per_caller_and_unsectioned(self):
        from uitk.bridge import Parameters

        first, second = Parameters.carrier_spec(), Parameters.carrier_spec()
        self.assertIsNot(first, second)
        self.assertIsNot(first.choices, second.choices)
        self.assertEqual(first.section, "")
        self.assertEqual(Parameters.carrier_spec(section="Export").section, "Export")

    def test_rig_mode_vocabulary_is_pythontk_s_own(self):
        """The rig-mode choice renders pythontk's RIG_MODES vocabulary -- like the
        carrier, one spelling for every panel and every producer."""
        from pythontk import RIG_MODE_PARAM, RIG_MODES
        from uitk.bridge import Parameters

        spec = Parameters.rig_mode_spec()
        self.assertEqual(spec.key, RIG_MODE_PARAM)
        self.assertEqual(spec.kind, "choice")
        self.assertEqual([value for _label, value in spec.choices], list(RIG_MODES))
        # The first is what an undecided request gets.
        self.assertEqual(spec.default, RIG_MODES[0])
        self.assertEqual(Parameters.rig_mode_spec(default="bake").default, "bake")
        # Every choice is worded, and no word is said of a mode there is not.
        self.assertNotIn("Auto", spec.tooltip)
        for label, value in spec.choices:
            self.assertNotEqual(label, value)
            self.assertIn(f"{label}:", spec.tooltip)

    def test_rig_mode_spec_is_distinct_per_caller_and_unsectioned(self):
        from uitk.bridge import Parameters

        first, second = Parameters.rig_mode_spec(), Parameters.rig_mode_spec()
        self.assertIsNot(first, second)
        self.assertIsNot(first.choices, second.choices)
        self.assertEqual(first.section, "")
        self.assertEqual(Parameters.rig_mode_spec(section="Export").section, "Export")

    def test_scope_vocabulary_is_pythontk_s_own(self):
        """The Scope choice renders ``ptk.HandoffScope``'s words, in its order --
        the resolver every host shares reads exactly these."""
        from uitk.bridge import Parameters

        spec = Parameters.scope_spec()
        self.assertEqual(spec.key, ptk.HandoffScope.PARAM)
        self.assertEqual(
            [value for _label, value in spec.choices], list(ptk.HandoffScope.WORDS)
        )
        self.assertEqual(
            [label for label, _value in spec.choices],
            ["Selected", "Entire Scene", "Visible Only"],
        )
        self.assertEqual(spec.default, "selected")
        self.assertEqual(spec.section, "Export")


class TestScopedObjects(unittest.TestCase):
    """``scoped_objects``: the SCOPE param in, the host's resolver, a scope-aware warning."""

    @staticmethod
    def _slot(objects):
        import logging
        import types

        asked = []
        logger = logging.getLogger("test_scoped_objects")
        slot = types.SimpleNamespace(
            bridge=types.SimpleNamespace(logger=logger),
            resolve_scope_objects=lambda scope: asked.append(scope) or list(objects),
            empty_scope_message=ParamPanelSlots.empty_scope_message,
        )
        return slot, asked, logger

    def test_a_panel_without_scope_resolves_the_selection(self):
        slot, asked, _logger = self._slot(["a"])
        self.assertEqual(ParamPanelSlots.scoped_objects(slot, {}), ["a"])
        self.assertEqual(ParamPanelSlots.scoped_objects(slot, None), ["a"])
        self.assertEqual(asked, ["selected", "selected"])

    def test_the_param_value_reaches_the_resolver(self):
        slot, asked, _logger = self._slot(["a"])
        ParamPanelSlots.scoped_objects(slot, {"SCOPE": "visible"})
        self.assertEqual(asked, ["visible"])

    def test_an_empty_scope_warns_in_its_own_words(self):
        slot, _asked, logger = self._slot([])
        with self.assertLogs(logger, "WARNING") as logs:
            ParamPanelSlots.scoped_objects(slot, {"SCOPE": "all"})
        self.assertIn("scene contains no mesh", logs.output[0])
        from unittest import mock

        with mock.patch.object(logger, "warning") as warning:
            ParamPanelSlots.scoped_objects(slot, {"SCOPE": "all"}, warn=False)
        warning.assert_not_called()

    def test_messages_follow_the_scope_words(self):
        message = ParamPanelSlots.empty_scope_message
        self.assertIn("Nothing selected", message("selected"))
        self.assertIn("Nothing selected", message("bogus"))
        self.assertIn("scene contains no mesh", message("all"))
        self.assertIn("scene contains no mesh", message("scene"))
        self.assertIn("No visible mesh", message("visible"))


class TestParamRegistry(unittest.TestCase):
    """``ParamRegistry``: a bridge declares ``PARAMS``, the wrappers are inherited."""

    @staticmethod
    def _registry(**attrs):
        from uitk.bridge import ParamRegistry

        params = {
            "SIZE": AttributeSpec(key="SIZE", kind="int", default=1024),
            "FAST": AttributeSpec(key="FAST", kind="bool", default=True),
            "NAME": AttributeSpec(key="NAME", kind="str", default="a b"),
        }
        return type("Parameters", (ParamRegistry,), dict(PARAMS=params, **attrs))

    def test_the_wrappers_bind_the_declared_params(self):
        reg = self._registry()
        self.assertEqual(reg.defaults(), {"SIZE": 1024, "FAST": True, "NAME": "a b"})
        self.assertEqual(
            reg.referenced_keys("x = __SIZE__; y = __FAST__; z = __OTHER__"),
            {"SIZE", "FAST"},
        )
        self.assertIsNone(reg.SUPERSESSIONS)

    def test_render_context_defaults_to_python_literals(self):
        ctx = self._registry().render_context({"FAST": False, "NAME": "x", "RAW": 3})
        self.assertEqual(ctx, {"FAST": "False", "NAME": "'x'", "RAW": "3"})

    def test_a_registry_picks_its_formatter(self):
        reg = self._registry(FORMATTER=Formatters.lua_literal)
        self.assertEqual(reg.render_context({"FAST": False})["FAST"], "false")
        # ...and a one-off second language for the same values.
        self.assertEqual(
            reg.render_context({"NAME": 'a"b'}, formatter=Formatters.js_literal),
            {"NAME": '"a\\"b"'},
        )

    def test_it_is_a_params_module(self):
        """What ParamPanelSlots reads: PARAMS, referenced_keys, SUPERSESSIONS."""
        rule = (("FAST", ("SIZE",), "Inactive while Fast is on."),)
        reg = self._registry(SUPERSESSIONS=rule)
        slot = _bare_slot(params_module=reg)
        self.assertEqual(slot.param_supersessions(), rule)
        self.assertIs(slot.params_module.PARAMS, reg.PARAMS)

    def test_an_override_reaches_the_default_through_super(self):
        from uitk.bridge import ParamRegistry

        class Parameters(ParamRegistry):
            PARAMS = {"SIZE": AttributeSpec(key="SIZE", kind="int", default=8)}

            @classmethod
            def referenced_keys(cls, script_text):
                return super().referenced_keys(script_text.upper())

        self.assertEqual(Parameters.referenced_keys("__size__"), {"SIZE"})


class TestOutputDirRowPersistence(BaseTestCase):
    """The Output Dir row's persistence + clear-button opt-ins.

    ``OUTPUT_DIR_PERSISTS`` decides whether the field is saved to QSettings and
    restored next session. It must be stamped onto the edit BEFORE the window
    registers it -- ``register_widget`` only defaults ``restore_state`` to True
    when the attribute is absent, so a knob applied later would be ignored.

    The clear button is a separate, per-panel opt-in through the existing
    ``_configure_output_dir_options`` hook (Substance turns it on; a field whose
    value only ever arrives from a file dialog leaves it off).
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Switchboard does this at construction; these tests build the row
        # standalone, and the option-box calls need the QLineEdit property.
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        OptionBoxManager.patch_common_widgets()

    def _build(self, cls):
        """Run ``_build_output_dir_row`` on *cls* against a stub ``ui`` and
        return the line edit it created."""
        group = QtWidgets.QGroupBox()
        QtWidgets.QVBoxLayout(group)
        combo = QtWidgets.QComboBox(group)
        group.layout().addWidget(combo)

        class _Ui:
            pass

        slots = object.__new__(cls)
        slots.ui = _Ui()
        slots.ui.grp_process = group
        slots.ui.cmb000 = combo
        slots._build_output_dir_row()
        self.addCleanup(group.deleteLater)
        return slots._output_dir_edit

    def test_default_persists(self):
        self.assertTrue(ParamPanelSlots.OUTPUT_DIR_PERSISTS)
        self.assertTrue(self._build(ParamPanelSlots).restore_state)

    def test_opt_out_marks_the_edit_non_restoring(self):
        class _Transient(ParamPanelSlots):
            LOG_TAG = "transient_bridge"
            OUTPUT_DIR_PERSISTS = False

        self.assertFalse(self._build(_Transient).restore_state)

    def test_clear_button_opt_in_through_the_options_hook(self):
        from uitk.widgets.optionBox.options.clear import ClearOption

        class _Clearable(ParamPanelSlots):
            LOG_TAG = "clearable_bridge"

            def _configure_output_dir_options(self, edit):
                super()._configure_output_dir_options(edit)
                edit.option_box.clear_option = True

        plain = self._build(ParamPanelSlots).option_box.get_options()
        self.assertFalse([o for o in plain if isinstance(o, ClearOption)])

        opted_in = self._build(_Clearable).option_box.get_options()
        self.assertTrue([o for o in opted_in if isinstance(o, ClearOption)])


class TestLiveParamsStayOutOfPresets(BaseTestCase):
    """``AttributeSpec(preset=False)``: a live switch is never a preset value.

    The WebXR Preview's Sharing row acts the moment it changes -- picking a
    provider opens a public link. As a preset value it opened one whenever a
    preset saved with it on was loaded (every preset saved since the row
    defaulted to "auto" carried "auto"), and Reset to Defaults took a live
    share down for every guest.
    """

    SPECS = {
        "quality": AttributeSpec(
            key="quality", kind="choice", default="low", choices=["low", "high"]
        ),
        "share": AttributeSpec(
            key="share",
            kind="choice",
            default="off",
            choices=["off", "auto"],
            preset=False,
        ),
    }

    def _slots(self, semantic=False):
        from uitk.widgets._layout_items import _LayoutItems

        tmp = self.tmp = Path(tempfile.mkdtemp(prefix="bridge_live_params_"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        specs = self.SPECS
        store = (
            ptk.PresetStore("live_params", "uitk_test", user_dir=str(tmp / "user"))
            if semantic
            else None
        )

        class Panel(ParamPanelSlots):
            PRESETS_ROOT = tmp / "widget_state"
            params_module = type("Params", (), {"PARAMS": specs})

            def make_preset_store(self):
                return store

        slots = object.__new__(Panel)
        slots._param_widgets = {
            key: KindFactory.make_widget(spec) for key, spec in specs.items()
        }
        group = QtWidgets.QGroupBox()
        self.addCleanup(group.deleteLater)
        QtWidgets.QVBoxLayout(group).addWidget(QtWidgets.QPushButton(group))
        templates = QtWidgets.QComboBox()
        self.addCleanup(templates.deleteLater)
        templates.addItem("t", ("t", "m"))
        slots.ui = type(
            "Ui",
            (),
            {
                "grp_process": group,
                "b000": _LayoutItems.widget_at(group.layout(), 0),
                "cmb000": templates,
            },
        )()
        slots._preset_combo = None
        slots._build_preset_controls()
        self.changes = []
        KindFactory.connect_changed(
            slots._param_widgets["share"], lambda *a: self.changes.append(a)
        )
        return slots

    def _read(self, slots, key):
        return KindFactory.read_value(slots._param_widgets[key])

    def _set(self, slots, key, value):
        KindFactory.set_value(slots._param_widgets[key], value)

    def test_a_preset_neither_saves_nor_sets_the_switch(self):
        for semantic in (False, True):
            with self.subTest(semantic=semantic):
                slots = self._slots(semantic)
                self._set(slots, "quality", "high")
                self._set(slots, "share", "auto")
                slots._preset_mgr.save("p")
                path = next(self.tmp.rglob("p.json"))
                data = json.loads(path.read_text(encoding="utf-8"))
                self.assertNotIn("share", data)
                # A preset saved before the switch was kept out still holds it.
                data["share"] = "auto"
                path.write_text(json.dumps(data), encoding="utf-8")
                self._set(slots, "share", "off")
                self._set(slots, "quality", "low")
                self.changes.clear()
                slots._preset_mgr.load("p")
                self.assertEqual(self._read(slots, "quality"), "high")
                self.assertEqual(self._read(slots, "share"), "off")
                self.assertEqual(
                    self.changes, [], "loading a preset flipped the switch"
                )

    def test_reset_leaves_the_switch_as_it_is(self):
        slots = self._slots()
        self._set(slots, "quality", "high")
        self._set(slots, "share", "auto")
        self.changes.clear()
        slots._reset_btn.click()
        self.assertEqual(self._read(slots, "quality"), "low")
        self.assertEqual(self._read(slots, "share"), "auto")
        self.assertEqual(self.changes, [])


class TestBridgeResetGrammar(BaseTestCase):
    """A bridge's Reset to Defaults speaks uitk's shared reset grammar.

    It used to wire its own click and a one-line tooltip, so the rizom (and
    every other bridge) panel never offered Shift+Click (save the current
    values as the defaults) or Ctrl+Shift+Click (back to the factory ones)
    that the menu footer and the Lightmap Baker teach.
    """

    SPECS = TestLiveParamsStayOutOfPresets.SPECS
    _slots = TestLiveParamsStayOutOfPresets._slots
    _read = TestLiveParamsStayOutOfPresets._read
    _set = TestLiveParamsStayOutOfPresets._set

    def _hosted(self):
        """A bridge whose window keeps settings (the saved defaults' store)."""
        from uitk.managers.state_manager import StateManager

        slots = self._slots()
        settings = QtCore.QSettings("uitk_test", "bridge_reset_grammar")
        settings.clear()
        self.addCleanup(settings.clear)
        slots.ui.grp_process.state = StateManager(settings)
        return slots

    def _click(self, slots, modifiers=QtCore.Qt.NoModifier):
        slots._reset_gesture._modifiers = lambda: modifiers
        slots._reset_btn.click()

    def test_the_tooltip_teaches_the_modifiers(self):
        tip = self._hosted()._reset_btn.toolTip()
        self.assertIn("Shift", tip)
        self.assertIn("Ctrl", tip)

    def test_shift_click_makes_the_current_values_the_defaults(self):
        slots = self._hosted()
        self._set(slots, "quality", "high")
        self._set(slots, "share", "auto")
        self._click(slots, QtCore.Qt.ShiftModifier)
        self._set(slots, "quality", "low")
        self._set(slots, "share", "off")
        self._click(slots)
        self.assertEqual(self._read(slots, "quality"), "high")
        # A live switch is neither saved as a default nor reset.
        self.assertEqual(self._read(slots, "share"), "off")
        slots._reset_gesture.refresh_tooltip()
        self.assertIn("saved defaults are in use", slots._reset_btn.toolTip())

    def test_ctrl_shift_click_forgets_them(self):
        slots = self._hosted()
        self._set(slots, "quality", "high")
        self._click(slots, QtCore.Qt.ShiftModifier)
        self._click(slots, QtCore.Qt.ControlModifier | QtCore.Qt.ShiftModifier)
        self.assertEqual(self._read(slots, "quality"), "low")
        self._set(slots, "quality", "high")
        self._click(slots)
        self.assertEqual(self._read(slots, "quality"), "low")

    def test_a_saved_value_the_registry_dropped_resets_to_its_default(self):
        """A saved default naming a retired choice is ignored by the widget --
        the reset must land on the registry default, not leave the field
        wherever it was."""
        from uitk.bridge._presets import _BridgeDefaults

        slots = self._hosted()
        slots.ui.grp_process.state.save_custom(
            _BridgeDefaults.KEY, {"quality": "retired"}
        )
        self._set(slots, "quality", "high")
        self._click(slots)
        self.assertEqual(self._read(slots, "quality"), "low")

    def test_a_reset_lets_go_of_the_preset_a_save_keeps_it(self):
        slots = self._hosted()
        slots._preset_mgr.save("p")
        slots._preset_mgr.load("p")
        self._click(slots, QtCore.Qt.ShiftModifier)
        self.assertEqual(slots._preset_mgr.active_preset, "p")
        self._click(slots)
        self.assertIsNone(slots._preset_mgr.active_preset)


class TestModeComboHidesWithNothingToChoose(BaseTestCase):
    """A mode combo (``TEMPLATE_MENU = False``) with one entry offers no choice.

    The WebXR preview's Source combo opened standalone held File on Disk alone
    -- a control the user could only read, above the Source Files row that
    already says the same thing. A template combo keeps its context menu
    (Refresh / Open Folder) however few entries it lists, so it stays.
    """

    def _populate(self, pairs, template_menu=False):
        slot = _bare_slot()
        slot.TEMPLATE_MENU = template_menu
        slot.list_template_modes = lambda: list(pairs)
        # Parented: a top-level widget never shown reads as hidden already.
        self._panel = QtWidgets.QWidget()
        self.addCleanup(self._panel.deleteLater)
        combo = QtWidgets.QComboBox(self._panel)
        slot._populate_template_combo(combo)
        return slot, combo

    def test_a_single_mode_hides_the_combo(self):
        _slot, combo = self._populate([("file", "")])
        self.assertTrue(combo.isHidden())
        self.assertEqual(combo.count(), 1, "hidden, still selected and readable")

    def test_two_modes_show_it_again(self):
        slot, combo = self._populate([("file", "")])
        slot.list_template_modes = lambda: [("selected", ""), ("file", "")]
        slot._populate_template_combo(combo)
        self.assertFalse(combo.isHidden())

    def test_a_template_combo_with_one_entry_keeps_its_menu_on_screen(self):
        _slot, combo = self._populate([("bake", "")], template_menu=True)
        self.assertFalse(combo.isHidden())


class TestScriptTiers(BaseTestCase):
    """Built-in scripts plus a person's own (``template_dirs``: theirs first):
    the file a name resolves to is the one every read uses, and the combo's
    menu copies a built-in into their folder to edit."""

    def setUp(self):
        super().setUp()
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.builtin, self.user = tmp / "builtin", tmp / "user"
        self.builtin.mkdir()
        (self.builtin / "import.py").write_text("X = __BUILTIN_KEY__\n", encoding="utf-8")
        (self.builtin / "lookdev.py").write_text("", encoding="utf-8")

    def _slot(self, tiered=True):
        keys = {"MY_KEY": None, "BUILTIN_KEY": None}
        registry = types.SimpleNamespace(PARAMS=keys, referenced_keys=lambda text: Parameters.referenced_keys(text, keys))
        slot = _bare_slot(registry)
        dirs = (self.user, self.builtin) if tiered else (self.builtin,)
        type(slot).template_dir = self.builtin
        type(slot).template_dirs = property(lambda _self: dirs)
        slot._bridge = types.SimpleNamespace(logger=mock.Mock())
        slot._selected_template_mode = lambda: ("import", "send_to")
        return slot

    def test_a_users_script_is_the_one_every_read_uses(self):
        self.user.mkdir()
        (self.user / "import.py").write_text("X = __MY_KEY__\n", encoding="utf-8")
        slot = self._slot()
        self.assertEqual(slot.template_path("import"), self.user / "import.py")
        self.assertEqual(slot.template_path("lookdev"), self.builtin / "lookdev.py")
        self.assertEqual(slot._params_part.relevant_keys(), {"MY_KEY"})

    def test_a_users_script_saved_in_another_encoding_still_shows_its_rows(self):
        """A row token is ASCII: one cp1252 letter in a comment never breaks
        the refresh."""
        self.user.mkdir()
        (self.user / "import.py").write_bytes(b"# caf\xe9\nX = __MY_KEY__\n")
        self.assertEqual(self._slot()._params_part.relevant_keys(), {"MY_KEY"})

    def test_untiered_panels_read_their_one_folder(self):
        slot = self._slot(tiered=False)
        self.assertIsNone(slot.user_scripts_dir)
        self.assertEqual(slot.template_path("import"), self.builtin / "import.py")

    def test_copy_to_my_scripts_duplicates_the_selected_script_to_edit(self):
        slot = self._slot()
        slot.refresh_templates = mock.Mock()
        slot.reveal_folder = mock.Mock(return_value=True)
        slot.copy_to_my_scripts()
        copy = self.user / "import.py"
        self.assertEqual(copy.read_text(encoding="utf-8"), "X = __BUILTIN_KEY__\n")
        slot.refresh_templates.assert_called_once()
        slot.reveal_folder.assert_called_once_with(self.user)
        # A second copy never overwrites the person's edits.
        copy.write_text("edited\n", encoding="utf-8")
        slot.copy_to_my_scripts()
        self.assertEqual(copy.read_text(encoding="utf-8"), "edited\n")

    def test_open_folder_reveals_the_persons_own_folder(self):
        slot = self._slot()
        slot.reveal_folder = mock.Mock(return_value=True)
        slot.open_templates_folder()
        self.assertTrue(self.user.is_dir(), "created so there is somewhere to drop a script")
        slot.reveal_folder.assert_called_once_with(self.user)

    def test_the_combo_marks_a_persons_own_scripts(self):
        self.user.mkdir()
        (self.user / "mine.py").write_text("", encoding="utf-8")
        slot = self._slot()
        slot.TEMPLATE_MENU = True
        slot.list_template_modes = lambda: [("import", "send_to"), ("mine", "send_to")]
        panel = QtWidgets.QWidget()
        self.addCleanup(panel.deleteLater)
        combo = QtWidgets.QComboBox(panel)
        slot._populate_template_combo(combo)
        # Marked beside the label, never in it: the selection persists by label.
        self.assertEqual([combo.itemText(i) for i in range(2)], ["import (send_to)", "mine (send_to)"])
        self.assertFalse(combo.itemData(0, QtCore.Qt.FontRole))
        self.assertTrue(combo.itemData(1, QtCore.Qt.FontRole).italic())
        self.assertIn(str(self.user / "mine.py"), combo.itemData(1, QtCore.Qt.ToolTipRole))

    def _combo(self, slot):
        panel = QtWidgets.QWidget()
        self.addCleanup(panel.deleteLater)
        return QtWidgets.QComboBox(panel)

    def test_a_refresh_keeps_the_script_the_person_picked(self):
        """Refresh and Copy to My Scripts repopulate the combo; the selection
        must survive it, or the next Run runs the default script."""
        slot = self._slot()
        slot.TEMPLATE_MENU = True
        slot.list_template_modes = lambda: [("import", "send_to"), ("lookdev", "send_to")]
        combo = self._combo(slot)
        slot._populate_template_combo(combo)
        combo.setCurrentIndex(1)
        slot.list_template_modes = lambda: [("a_new", "send_to"), ("import", "send_to"), ("lookdev", "send_to")]
        slot._populate_template_combo(combo)
        self.assertEqual(_TemplateCombo.pair_of(combo), ("lookdev", "send_to"))
        # A script no longer listed falls back to the panel's initial entry.
        slot.list_template_modes = lambda: [("a_new", "send_to"), ("import", "send_to")]
        slot._populate_template_combo(combo)
        self.assertEqual(combo.currentIndex(), 0)

    def test_copy_to_my_scripts_keeps_the_copied_script_selected(self):
        """Driven for real: the copy refreshes the combo, which then lists the
        person's copy under the same name, still selected."""
        slot = self._slot()
        slot.TEMPLATE_MENU = True
        slot.reveal_folder = mock.Mock(return_value=True)
        slot._on_template_changed = lambda: None
        slot.list_template_modes = lambda: [("import", "send_to"), ("lookdev", "send_to")]
        slot.ui = types.SimpleNamespace(cmb000=self._combo(slot))
        combo = slot.ui.cmb000
        slot._populate_template_combo(combo)
        combo.setCurrentIndex(1)
        del slot._selected_template_mode  # read the real combo
        slot.copy_to_my_scripts()
        self.assertTrue((self.user / "lookdev.py").is_file())
        self.assertEqual(_TemplateCombo.pair_of(combo), ("lookdev", "send_to"))
        self.assertTrue(combo.itemData(1, QtCore.Qt.FontRole).italic())

    def test_an_edited_row_line_takes_effect_without_a_restart(self):
        """A registry is module-global: a script row added once must still
        follow the person's edits to its line (default, kind), in this panel
        and in one opened later."""
        self.user.mkdir()
        script = self.user / "import.py"
        script.write_text('# Row: __ITERATIONS__ int 4 "Iterations"\n', encoding="utf-8")
        params = {"BUILTIN_KEY": AttributeSpec(key="BUILTIN_KEY", kind="int", default=1)}

        def panel():
            slot = _built_rows(params)
            type(slot).template_dirs = property(lambda _self: (self.user, self.builtin))
            slot._selected_template_mode = lambda: ("import", "send_to")
            slot._relevant_param_keys = lambda: set(params)
            return slot

        slot = panel()
        self.assertEqual(slot.add_script_rows(), ["ITERATIONS"])
        script.write_text('# Row: __ITERATIONS__ float 8.5 "Iterations"\n', encoding="utf-8")
        self.assertEqual(slot.add_script_rows(), ["ITERATIONS"])
        self.assertEqual((params["ITERATIONS"].kind, params["ITERATIONS"].default), ("float", 8.5))
        self.assertEqual(slot.collect_param_values()["ITERATIONS"], 8.5)
        self.assertEqual(list(slot._param_widgets), ["BUILTIN_KEY", "ITERATIONS"])
        # A panel opened later builds the registry's script row, then follows the line.
        script.write_text('# Row: __ITERATIONS__ int 2 "Iterations"\n', encoding="utf-8")
        later = panel()
        self.assertEqual(later.add_script_rows(), ["ITERATIONS"])
        self.assertEqual(later.collect_param_values()["ITERATIONS"], 2)

    def test_a_persons_script_shows_the_rows_it_declares(self):
        """A registry knows only the built-in rows; a script's ``Row:`` lines
        add its own, which the panel then shows and sends like any other. A
        declaration of a key the registry has leaves the built-in row alone."""
        self.user.mkdir()
        (self.user / "import.py").write_text(
            '# Row: __ITERATIONS__ int 4 "Iterations" min=1 max=64\n'
            '# Row: __BUILTIN_KEY__ str "a script\'s guess"\n'
            "N = args['ITERATIONS']\n",
            encoding="utf-8",
        )
        builtin = AttributeSpec(key="BUILTIN_KEY", kind="int", default=1)
        params = {"BUILTIN_KEY": builtin}
        slot = _built_rows(params)
        type(slot).template_dirs = property(lambda _self: (self.user, self.builtin))
        slot._selected_template_mode = lambda: ("import", "send_to")
        slot._relevant_param_keys = lambda: set(params)
        self.assertEqual(slot.add_script_rows(), ["ITERATIONS"])
        self.assertIs(params["BUILTIN_KEY"], builtin)
        spec = params["ITERATIONS"]
        self.assertEqual((spec.kind, spec.default, spec.label, spec.maximum), ("int", 4, "Iterations", 64))
        self.assertEqual(spec.section, "Script")
        self.assertEqual(slot.collect_param_values(), {"BUILTIN_KEY": 1, "ITERATIONS": 4})
        self.assertEqual(slot.add_script_rows(), [], "a second pass adds nothing")

    def test_the_combo_persists_its_script_by_name_not_row(self):
        """The list is the person's scripts beside the bundled ones, sorted: a
        saved row would land on another script once one is added."""
        slot = self._slot()
        slot.TEMPLATE_MENU = False
        slot.list_template_modes = lambda: [("import", "send_to")]
        slot._on_template_changed = lambda: None
        panel = QtWidgets.QWidget()
        self.addCleanup(panel.deleteLater)
        combo = QtWidgets.QComboBox(panel)
        slot.cmb000_init(combo)
        self.assertEqual(combo.restore_by, "text")


class TestBridgeSlotsFacade(BaseTestCase):
    """What a bridge panel's subclasses and its tests reach, whatever object
    behind the panel does the work: the hooks a subclass overrides are the
    ones the machinery runs, an instance attribute a stub sets is the one it
    reads, and the private names tentacle's panels use keep their meaning."""

    @staticmethod
    def _ui(slot):
        """A stub ``ui``: grp_process holding cmb000 then b000, and a log pane."""
        slot.ui = QtWidgets.QWidget()
        slot.ui.grp_process = QtWidgets.QGroupBox(slot.ui)
        QtWidgets.QVBoxLayout(slot.ui.grp_process)
        slot.ui.cmb000 = QtWidgets.QComboBox(slot.ui.grp_process)
        slot.ui.b000 = QtWidgets.QPushButton(slot.ui.grp_process)
        slot.ui.grp_process.layout().addWidget(slot.ui.cmb000)
        slot.ui.grp_process.layout().addWidget(slot.ui.b000)
        slot.ui.txt000 = QtWidgets.QTextEdit(slot.ui)
        return slot.ui

    def test_a_stub_built_with_new_reads_the_names_it_set(self):
        """tentacle's panel tests build a panel with ``__new__`` and set only
        what the method under test reads."""
        slot = _bare_slot(type("_Registry", (), {"PARAMS": PARAMS}))
        slot._output_dir_edit = QtWidgets.QLineEdit("  C:/out  ")
        self.assertEqual(slot.resolved_output_dir(), "C:/out")
        spin = KindFactory.make_widget(PARAMS["align_downscale"])
        slot._param_widgets = {"align_downscale": spin}
        slot._write_param("align_downscale", 4)
        self.assertEqual(slot._read_param("align_downscale"), 4)
        self.assertEqual(slot.collect_param_values(), {"align_downscale": 4})

    def test_instance_overrides_reach_the_internal_callers(self):
        """A stub's ``slots.resolved_output_dir = lambda: ...`` (and the like)
        is what the resolution chain and the supersessions read."""
        slot = _bare_slot(type("_Registry", (), {"PARAMS": PARAMS}))
        slot.LOG_TAG = "facade_probe"
        slot.resolved_output_dir = lambda: "C:/typed"
        self.assertEqual(slot.require_output_dir(), "C:/typed")

        greyed = {}
        slot.param_supersessions = lambda: (("depth_filter", ("face_count",), "why"),)
        slot._param_widgets = {"depth_filter": object()}
        slot._read_param = lambda key: True
        slot.set_param_enabled = lambda key, on, reason="": greyed.__setitem__(
            key, (on, reason)
        )
        slot._refresh_param_enablement()
        self.assertEqual(greyed, {"face_count": (False, "why")})

    def test_the_protected_hooks_a_subclass_overrides_are_the_ones_run(self):
        calls = []

        class _Registry:
            pass

        _Registry.PARAMS = {
            "a": AttributeSpec(key="a", kind="int", default=1, section="One")
        }

        class _Panel(ParamPanelSlots):
            params_module = _Registry
            template_dir = Path(".")
            TEMPLATE_MENU = False

            def list_template_modes(self):
                return [("first", "send"), ("second", "send")]

            @staticmethod
            def _format_combo_label(template, mode):
                calls.append(("label", template))
                return template.upper()

            def _relevant_param_keys(self):
                calls.append("relevant")
                return {"a"}

            def _refresh_param_enablement(self):
                calls.append("enablement")
                super()._refresh_param_enablement()

            def _log_template_description(self):
                calls.append("describe")

            def _fold_section(self, section, folded):
                calls.append(("fold", section, folded))
                super()._fold_section(section, folded)

        slot = _Panel.__new__(_Panel)
        self._ui(slot)
        # What __init__ would have set; a stub sets it by hand.
        slot._param_widgets, slot._param_rows, slot._param_labels = {}, {}, {}
        slot._param_section, slot._section_separators = {}, {}
        slot._preset_mgr = None
        slot._build_param_widgets()
        slot._populate_template_combo(slot.ui.cmb000)
        self.assertEqual(slot.ui.cmb000.itemText(0), "FIRST")
        slot._on_template_changed()
        self.assertEqual(
            calls,
            [
                ("label", "first"),
                ("label", "second"),
                "relevant",
                "enablement",
                "describe",
            ],
        )
        slot._section_separators["One"].setChecked(False)
        self.assertEqual(calls[-1], ("fold", "One", True))
        self.assertIn("One", slot._folded_sections)

    def test_super_reaches_the_default_of_each_hook(self):
        """A subclass that extends a hook (``super()._apply_param_dict`` in the
        photogrammetry panels, ``super()._refresh_param_visibility`` in the
        WebXR preview) gets the shared default."""
        slot = _bare_slot(type("_Registry", (), {"PARAMS": PARAMS}))
        spin = KindFactory.make_widget(PARAMS["align_downscale"])
        slot._param_widgets = {"align_downscale": spin}
        applied = ParamPanelSlots._apply_param_dict(
            slot, {"align_downscale": 3, "unknown": 1}
        )
        self.assertEqual(applied, 1)
        self.assertEqual(slot._read_param("align_downscale"), 3)

    def test_a_panel_rebuilds_its_state_on_init(self):
        """``__init__`` starts each part fresh, as the attribute resets it
        replaced did."""
        import types

        slot = _bare_slot(type("_Registry", (), {"PARAMS": {}}))
        slot.UI_NAME = "facade_probe"
        slot.REQUIRE_OUTPUT_DIR = False
        slot._param_widgets = {"stale": object()}
        sb = types.SimpleNamespace(loaded_ui=types.SimpleNamespace())
        sb.loaded_ui.facade_probe = self._ui(slot)
        # No PRESETS_ROOT: the build stops at the preset controls, past the reset.
        with self.assertRaises(ValueError):
            ParamPanelSlots.__init__(slot, sb)
        self.assertNotIn("stale", slot._param_widgets)


class _WindowPanelSlots(ParamPanelSlots):
    """A panel of its own words over the shared layout: no ``.ui``."""

    UI_NAME = "probe_scripts"
    PRESETS_ROOT = Path("uitk_tests/probe_scripts")
    TEMPLATE_MENU = False
    template_dir = Path(__file__).parent
    params_module = type("_Registry", (), {"PARAMS": PARAMS})

    UI_WIDTH = 344
    UI_DESCRIPTION = "Runs a probe."
    RUN_LABEL = "Run in Probe"
    RUN_TOOLTIP = "Run the chosen script."
    TEMPLATE_TOOLTIP = "Pick a script."
    LOG_TOOLTIP = "What the script said."
    LOG_MIN_HEIGHT = 110

    def make_bridge(self):
        return None

    def list_template_modes(self):
        return [("first", ""), ("second", ""), ("third", "")]

    def _relevant_param_keys(self):
        return set(PARAMS)


class TestPanelLayout(QtBaseTestCase):
    """uitk ships the panel's one layout: a panel states its words and sizes on
    its Slots class, and what the copy of the layout it had before saved comes
    back in it (2026-12-23)."""

    #: The hand-written log group of the layout each panel used to copy.
    OLD_LOG = """
       <widget class="CollapsableGroup" name="output_grp">
        <property name="font"><font><bold>true</bold></font></property>
        <property name="title"><string>• • •</string></property>
        <property name="alignment"><set>Qt::AlignCenter</set></property>
        <layout class="QVBoxLayout" name="outputLayout">
         <property name="spacing"><number>1</number></property>
         <property name="leftMargin"><number>0</number></property>
         <property name="topMargin"><number>0</number></property>
         <property name="rightMargin"><number>0</number></property>
         <property name="bottomMargin"><number>0</number></property>
         <item>
          <widget class="QTextBrowser" name="txt000">
           <property name="minimumSize"><size><width>0</width><height>110</height></size></property>
           <property name="openLinks"><bool>false</bool></property>
           <property name="openExternalLinks"><bool>false</bool></property>
          </widget>
         </item>
        </layout>
       </widget>"""

    def _sb(self, **kwargs):
        sb = Switchboard(slot_source=_WindowPanelSlots, **kwargs)
        self.addCleanup(sb.deleteLater)
        return sb

    def _panel(self, sb):
        ui = sb.loaded_ui.probe_scripts
        self.addCleanup(ui.close)
        ui.show()
        QtWait.pump()
        return ui

    @staticmethod
    def _names(ui):
        return {
            w.objectName(): type(w).__name__
            for w in ui.findChildren(QtWidgets.QWidget)
            if w.objectName() and not w.objectName().startswith("qt_")
        }

    def test_the_layout_holds_the_classes_words_and_sizes(self):
        sb = self._sb()
        self.assertEqual(sb.ui_names(), ["probe_scripts"])
        ui = sb.loaded_ui.probe_scripts
        self.assertEqual(ui.header.title(), "PROBE SCRIPTS")
        self.assertEqual(ui.centralWidget().minimumWidth(), 344)
        self.assertEqual(ui.b000.text(), "Run in Probe")
        self.assertEqual(ui.b000.toolTip(), "Run the chosen script.")
        self.assertEqual(ui.cmb000.toolTip(), "Pick a script.")
        self.assertEqual(ui.txt000.toolTip(), "What the script said.")
        self.assertEqual(ui.txt000.minimumHeight(), 110)
        (entry,) = [e for e in sb.handlers.ui.entries() if e.name == "probe_scripts"]
        self.assertEqual(entry.description, "Runs a probe.")

    def test_a_title_of_its_own(self):
        with mock.patch.object(_WindowPanelSlots, "UI_TITLE", "OTHER NAME"):
            ui = self._sb().loaded_ui.probe_scripts
        self.assertEqual(ui.header.title(), "OTHER NAME")
        self.assertEqual(ui.objectName(), "probe_scripts")

    def test_the_compiled_loader_builds_it_too(self):
        folder = Path(tempfile.mkdtemp(prefix="compiled_panel_"))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        copy = shutil.copy(ParamPanelSlots.UI_LAYOUT, folder)  # compiled beside itself
        runtime = self._names(self._panel(self._sb()))
        with mock.patch.object(_WindowPanelSlots, "UI_LAYOUT", Path(copy)):
            ui = self._panel(self._sb(loader="compiled"))
        self.assertTrue((folder / "param_panel_ui.py").is_file())
        self.assertEqual(self._names(ui), runtime)
        self.assertEqual(ui.txt000.toolTip(), "What the script said.")

    def test_the_names_its_slots_and_saved_state_read(self):
        """Every one is a published name: panels read them as ``ui.<name>`` and
        their state is saved under them."""
        names = self._names(self._panel(self._sb()))
        self.assertLessEqual(
            {
                "central_widget": "QWidget",
                "header": "Header",
                "grp_process": "QGroupBox",
                "cmb000": "ComboBox",
                "b000": "PushButton",
                "output_grp": "LogPane",
                "txt000": "QTextBrowser",
                "footer": "Footer",
            }.items(),
            names.items(),
        )

    def test_what_the_panels_own_layout_saved_restores_in_the_shared_one(self):
        layout = ParamPanelSlots.UI_LAYOUT.read_text(encoding="utf-8")
        pane = re.search(r'\n +<widget class="LogPane".*?</widget>', layout, re.S)
        old = layout.replace(pane.group(0), self.OLD_LOG).replace(
            "<class>LogPane</class>", "<class>CollapsableGroup</class>"
        ).replace("uitk.widgets.log_pane", "uitk.widgets.collapsableGroup")
        folder = Path(tempfile.mkdtemp(prefix="old_panel_"))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        (folder / "probe_scripts.ui").write_text(old, encoding="utf-8")

        before = self._panel(self._sb(ui_source=str(folder)))
        self.assertEqual(type(before.output_grp).__name__, "CollapsableGroup")
        slots = before.sb.get_slots_instance(before)
        before.cmb000.setCurrentIndex(2)
        slots._write_param("align_downscale", 7)
        slots._write_param("depth_filter", "aggressive")
        slots._preset_mgr.save("mine")
        self.addCleanup(slots._preset_mgr.delete, "mine")
        before.resize(before.width() + 90, before.height() + 70)
        QtWait.pump()
        before.output_grp.setChecked(False)
        QtWait.pump()
        size, names = before.size(), self._names(before)
        before.close()
        QtWait.pump()

        after = self._panel(self._sb())
        self.assertEqual(type(after.output_grp).__name__, "LogPane")
        slots = after.sb.get_slots_instance(after)
        self.assertEqual(after.cmb000.currentIndex(), 2)
        self.assertEqual(slots._read_param("align_downscale"), 7)
        self.assertEqual(slots._read_param("depth_filter"), "aggressive")
        self.assertIn("mine", slots._preset_mgr.list())
        self.assertFalse(after.output_grp.isChecked())
        self.assertTrue(after.txt000.isHidden())
        self.assertEqual(after.size(), size)
        self.assertEqual(self._names(after).keys(), names.keys())


if __name__ == "__main__":
    unittest.main()
