# !/usr/bin/python
# coding=utf-8
"""Tests for PresetManager root resolution and legacy migration.

Covers the regression scenarios that motivated the consolidation:

* root resolution (default vs ``UITK_PRESETS_ROOT`` env override),
* relative-vs-absolute path handling in ``_resolve_preset_dir``,
* legacy migration copying the **entire** legacy package on first
  access — important for bridges whose presets live in per-template
  subdirs — not just the leaf the user happened to request,
* migration idempotency via the per-key sentinel,
* respect for pre-existing files at the new location.
"""

import os
import json
import shutil
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from qtpy import QtWidgets

from conftest import BaseTestCase, QtBaseTestCase, setup_qt_application

# QApplication needed because preset_manager imports from qtpy at module load.
app = setup_qt_application()

import uitk.managers.preset_manager as pm  # noqa: E402
from uitk.managers.preset_manager import (  # noqa: E402
    PresetManager,
    PRESETS_ROOT_ENV_VAR,
)

# The migration machinery's owner. PresetManager inherits it, but the drain calls
# its seams through THIS class -- patch them here, never on PresetManager.
from uitk.managers._preset_migration import _PresetRootMigration  # noqa: E402


def _delete_wired(combo):
    """Delete *combo* together with the option-box container ``wire_combo`` built.

    The wire reparents the combo into a parentless container that it shows, so
    deleting only the combo strands that container, toolbar and all, as a live
    top-level window for the rest of the process. Left to interpreter exit,
    dozens of them faulted the run there (Qt re-activating windows while
    Python tore them down in arbitrary order).
    """
    from qtpy import QtCore

    try:
        combo.window().deleteLater()
    except RuntimeError:  # already gone
        return
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)


class TestPresetsRootResolution(BaseTestCase):
    """``get_presets_root`` and ``_resolve_preset_dir`` semantics."""

    def setUp(self):
        super().setUp()
        self._tmp = Path(tempfile.mkdtemp(prefix="presets_root_"))
        self._prior_env = os.environ.pop(PRESETS_ROOT_ENV_VAR, None)
        # Reset the process-global guard so unrelated tests can't disable
        # legacy-cleanup behavior by running first.
        _PresetRootMigration._qt_roots_cleared = False

    def tearDown(self):
        if self._prior_env is None:
            os.environ.pop(PRESETS_ROOT_ENV_VAR, None)
        else:
            os.environ[PRESETS_ROOT_ENV_VAR] = self._prior_env
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().tearDown()

    def test_env_var_override_redirects_root(self):
        os.environ[PRESETS_ROOT_ENV_VAR] = str(self._tmp / "custom")
        self.assertEqual(PresetManager.get_presets_root(), self._tmp / "custom")

    def test_override_root_yields_no_legacy_drain_candidates(self):
        # REGRESSION (this destroyed a real preset store): the candidates are
        # absolute REAL machine paths and the drain hoists them with _merge_move —
        # a MOVE. `<generic>/uitk` IS the live store and `uitk` IS a known_pkg, so
        # against an overridden root the drain relocated the whole store into it;
        # a test that redirects the root and rmtree's it in teardown then deleted
        # the developer's presets outright. An explicit override must never pull
        # the machine's real dirs in.
        os.environ[PRESETS_ROOT_ENV_VAR] = str(self._tmp / "override")
        self.assertEqual(pm.PresetManager._legacy_qt_root_candidates(), [])

    def test_default_root_still_drains_legacy_candidates(self):
        # The guard must not disable migration for real users, who never set the
        # override — the candidates are still offered when the root is default.
        os.environ.pop(PRESETS_ROOT_ENV_VAR, None)
        self.assertTrue(pm.PresetManager._legacy_qt_root_candidates())

    def test_wrap_never_buries_a_package_outside_known_pkgs(self):
        # REGRESSION (this silently unbound every blendertk macro hotkey): the wrap
        # decided pre-wrap-ness from `known_pkgs`, derived from _LEGACY_PRESET_PATHS —
        # a table frozen at {uitk, mayatk, extapps}. So blendertk/ and shots/ read as
        # "non-known ⇒ pre-wrap" and were moved into <root>/uitk/<pkg>/. Because
        # _merge_move keeps the destination on collision and leaves the source, the
        # store SPLIT: .active relocated, m3trik.json stranded — PresetStore.active
        # then read None and apply_saved_macros fell back to the empty 'default'.
        root = self._tmp / "uitk"
        for pkg, leaf in (("blendertk", "macro_manager"), ("shots", "")):
            d = root / pkg / leaf if leaf else root / pkg
            d.mkdir(parents=True)
            (d / "m3trik.json").write_text('{"_meta": {"version": 1}}')

        # Fixture premise: the table the old denylist was derived from predates
        # blendertk — which is exactly why the wrap used to bury it.
        self.assertNotIn(
            "blendertk",
            {k.split("/")[0] for k in pm._LEGACY_PRESET_PATHS},
            "fixture premise: blendertk is not in _LEGACY_PRESET_PATHS",
        )

        pm.PresetManager._wrap_pre_wrap_uitk_state(root)

        self.assertTrue(
            (root / "blendertk" / "macro_manager" / "m3trik.json").is_file(),
            "the wrap buried blendertk/ into uitk/ — its presets become unreadable",
        )
        self.assertFalse(
            (root / "uitk" / "blendertk").exists(),
            "blendertk/ must never be relocated into the inner uitk/ wrapper",
        )
        self.assertTrue((root / "shots" / "m3trik.json").is_file())

    def test_wrap_still_moves_uitks_own_pre_wrap_state(self):
        # The allowlist must not disable the wrap's actual job: uitk's OWN root-level
        # state dirs still move down into the inner uitk/.
        root = self._tmp / "uitk"
        legacy = root / "style_presets"
        legacy.mkdir(parents=True)
        (legacy / "dark.json").write_text("{}")

        pm.PresetManager._wrap_pre_wrap_uitk_state(root)

        self.assertTrue(
            (root / "uitk" / "style_presets" / "dark.json").is_file(),
            "uitk's own pre-wrap state must still be wrapped",
        )

    def test_wrap_never_moves_the_files_beside_it(self):
        # On Linux <generic>/uitk/ is ~/.config/uitk/ -- also QSettings' INI home
        # for org "uitk" (shared.conf, GlobalStyle.conf, RecentValues.conf). The
        # wrap moved every top-level FILE along with the pre-wrap dirs, so any
        # pre-wrap evidence reset every uitk setting.
        root = self._tmp / "uitk"
        legacy = root / "style_presets"
        legacy.mkdir(parents=True)
        (legacy / "dark.json").write_text("{}")
        (root / "shared.conf").write_text("[General]\nkey=1\n")

        pm.PresetManager._wrap_pre_wrap_uitk_state(root)

        self.assertTrue((root / "uitk" / "style_presets" / "dark.json").is_file())
        self.assertTrue(
            (root / "shared.conf").is_file(),
            "a settings file beside the pre-wrap state was buried in uitk/uitk/",
        )
        self.assertFalse((root / "uitk" / "shared.conf").exists())

    def test_override_root_leaves_the_real_store_untouched(self):
        # End-to-end proof at the level that actually failed: run the real drain
        # with the root redirected, and assert a stand-in "real store" is neither
        # moved nor emptied. Pre-fix this MOVES fake_generic/uitk -> override/uitk.
        fake_generic = self._tmp / "generic"
        real_store = fake_generic / "uitk" / "mayatk" / "macro_manager"
        real_store.mkdir(parents=True)
        (real_store / "m3trik.json").write_text('{"_meta": {"version": 1}}')

        override = self._tmp / "override"
        os.environ[PRESETS_ROOT_ENV_VAR] = str(override)

        with (
            mock.patch.object(
                _PresetRootMigration,
                "QStandardPaths_genericConfigLocation",
                lambda: str(fake_generic),
            ),
            mock.patch.object(
                _PresetRootMigration,
                "QStandardPaths_writableLocation",
                lambda: str(fake_generic / "python"),
            ),
        ):
            _PresetRootMigration._qt_roots_cleared = False
            pm.PresetManager._maybe_clear_legacy_qt_roots()

        self.assertTrue(
            (real_store / "m3trik.json").is_file(),
            "the drain MOVED the real store into the overridden root — data loss",
        )

    def test_root_is_always_absolute(self):
        # Relative override values must still produce an absolute path so
        # callers can rely on ``relative_to`` and ``mkdir`` semantics.
        os.environ[PRESETS_ROOT_ENV_VAR] = "relative/subdir"
        root = PresetManager.get_presets_root()
        self.assertTrue(root.is_absolute(), f"root is relative: {root}")

    def test_relative_preset_dir_resolves_under_root(self):
        os.environ[PRESETS_ROOT_ENV_VAR] = str(self._tmp / "root")
        mgr = PresetManager(preset_dir="mayatk/color_manager")
        resolved = mgr._resolve_preset_dir("mayatk/color_manager")
        self.assertEqual(resolved, self._tmp / "root" / "mayatk" / "color_manager")

    def test_absolute_preset_dir_passed_through(self):
        os.environ[PRESETS_ROOT_ENV_VAR] = str(self._tmp / "root")
        abs_path = (self._tmp / "elsewhere").resolve()
        mgr = PresetManager(preset_dir=str(abs_path))
        self.assertEqual(mgr._resolve_preset_dir(str(abs_path)), abs_path)


class TestPresetsRootHasOneOwner(BaseTestCase):
    """uitk's presets root IS pythontk's user-config root -- one resolver, not two.

    ``PresetManager`` (the GUI store) and ``pythontk.PresetStore`` /
    ``UserConfig`` (the headless side) must land on the same directory, or a
    preset saved in a panel is invisible to the CLI that reads it. The two used
    to be hand-matched (Qt's ``GenericConfigLocation`` vs ``%LOCALAPPDATA%`` /
    ``$XDG_CONFIG_HOME``): equal on a plain machine, apart the moment an
    environment redirected one of them. Every redirect a test or a user can make
    must move both.
    """

    def setUp(self):
        super().setUp()
        self._tmp = Path(tempfile.mkdtemp(prefix="presets_owner_"))
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(shutil.rmtree, self._tmp, True)

    def _assert_one_root(self, expected=None):
        import pythontk as ptk

        root = PresetManager.get_presets_root()
        self.assertEqual(root, ptk.UserConfig.user_config_root())
        if expected is not None:
            self.assertEqual(root, Path(expected))
        return root

    def test_the_env_var_is_pythontks(self):
        import pythontk as ptk

        self.assertEqual(PRESETS_ROOT_ENV_VAR, ptk.UserConfig.CONFIG_ROOT_ENV_VAR)

    def test_default_root_matches(self):
        os.environ.pop(PRESETS_ROOT_ENV_VAR, None)
        self.assertEqual(self._assert_one_root().name, "uitk")

    def test_absolute_override_moves_both(self):
        os.environ[PRESETS_ROOT_ENV_VAR] = str(self._tmp / "custom")
        self._assert_one_root(self._tmp / "custom")

    def test_relative_and_user_overrides_move_both(self):
        for value in ("relative/subdir", "~/presets_owner_probe", "%TEMP%/x"):
            with self.subTest(value=value):
                os.environ[PRESETS_ROOT_ENV_VAR] = value
                self.assertTrue(self._assert_one_root().is_absolute())

    def test_an_os_level_redirect_moves_both(self):
        # The case the hand-matched pair got wrong: Qt reads the known folder,
        # not the environment, so a process started with a redirected
        # %LOCALAPPDATA% / $XDG_CONFIG_HOME split the GUI store from the
        # headless one.
        os.environ.pop(PRESETS_ROOT_ENV_VAR, None)
        os.environ["LOCALAPPDATA"] = str(self._tmp / "local")
        os.environ["XDG_CONFIG_HOME"] = str(self._tmp / "local")
        import platform

        expected = (
            None if platform.system() == "Darwin" else self._tmp / "local" / "uitk"
        )
        self._assert_one_root(expected)

    def test_an_os_level_redirect_never_drains_the_real_machine(self):
        # With the root no longer Qt's default location, the legacy drain's
        # candidates (Qt's REAL AppConfig / GenericConfig dirs) must not be
        # hoisted into it: `<qt generic>/uitk` is the live store, and moving it
        # into a redirected root is the store-destroying bug the env-var guard
        # exists for. A redirected environment means "use exactly this". Qt
        # ignores %LOCALAPPDATA% (Windows: no candidates) but reads
        # $XDG_CONFIG_HOME (Linux: its folders moved with the root), so the
        # rule is that nothing OUTSIDE the redirect is a candidate.
        import platform

        import pythontk as ptk

        redirect = str(self._tmp / "local")
        os.environ.pop(PRESETS_ROOT_ENV_VAR, None)
        os.environ["LOCALAPPDATA"] = redirect
        os.environ["XDG_CONFIG_HOME"] = redirect
        if platform.system() == "Darwin":
            self.skipTest("macOS resolves from $HOME, which Qt reads too")
        outside = [
            str(p)
            for p in pm.PresetManager._legacy_qt_root_candidates()
            if not ptk.FileUtils.is_under(str(p), redirect)
        ]
        self.assertEqual(outside, [])

    def test_pythontk_sandbox_moves_both(self):
        import pythontk as ptk

        with ptk.TestSandbox.user_config() as root:
            self._assert_one_root(root)

    def test_uitk_sandbox_moves_both(self):
        from uitk.testing import TestSandbox

        # conftest activated it at import; the setUp env patch restores after.
        os.environ[PRESETS_ROOT_ENV_VAR] = TestSandbox.presets()
        self._assert_one_root(TestSandbox.presets())

    def test_a_relative_preset_dir_lands_under_the_shared_root(self):
        import pythontk as ptk

        os.environ[PRESETS_ROOT_ENV_VAR] = str(self._tmp / "shared")
        mgr = PresetManager(preset_dir="somepkg/some_tool")
        store = ptk.PresetStore("some_tool", package="somepkg")
        self.assertEqual(mgr.preset_dir, store.user_dir)


class TestLegacyMigration(BaseTestCase):
    """End-to-end migration scenarios using an injected test key."""

    TEST_KEY = "uitk_test_pkg/sample_dir"
    SAVED_LEGACY_PATHS = None

    def setUp(self):
        super().setUp()
        self._tmp = Path(tempfile.mkdtemp(prefix="presets_migrate_"))
        self._new_root = self._tmp / "new"
        self._legacy_root = self._tmp / "legacy"
        # Fake AppConfigLocation + GenericConfigLocation under the tmp
        # dir so the legacy-root cleanup can drain them without ever
        # touching the developer's real config dirs.
        self._fake_appconfig = self._tmp / "fake_appconfig"
        self._fake_generic = self._tmp / "fake_generic"
        self._fake_appconfig.mkdir(parents=True, exist_ok=True)
        self._fake_generic.mkdir(parents=True, exist_ok=True)

        # Redirect the consolidated root.
        self._prior_env = os.environ.pop(PRESETS_ROOT_ENV_VAR, None)
        os.environ[PRESETS_ROOT_ENV_VAR] = str(self._new_root)

        # Inject a test entry into the legacy table.
        self.SAVED_LEGACY_PATHS = dict(pm._LEGACY_PRESET_PATHS)
        pm._LEGACY_PRESET_PATHS[self.TEST_KEY] = str(self._legacy_root)

        # Redirect the legacy Qt-root candidates to point at the fake
        # config dirs. Essential — without this, the cleanup would see
        # (and potentially modify) the developer's real config dirs.
        candidates = mock.patch.object(
            _PresetRootMigration,
            "_legacy_qt_root_candidates",
            lambda: [
                self._fake_appconfig / "m3trik" / "presets",
                self._fake_appconfig,
                self._fake_generic,
            ],
        )
        candidates.start()
        self.addCleanup(candidates.stop)

        # Reset the process-global cleanup guard so each test exercises
        # the cleanup branch when applicable.
        _PresetRootMigration._qt_roots_cleared = False

    def tearDown(self):
        # Restore the legacy table and env var.
        pm._LEGACY_PRESET_PATHS.clear()
        pm._LEGACY_PRESET_PATHS.update(self.SAVED_LEGACY_PATHS)
        if self._prior_env is None:
            os.environ.pop(PRESETS_ROOT_ENV_VAR, None)
        else:
            os.environ[PRESETS_ROOT_ENV_VAR] = self._prior_env
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().tearDown()

    def _write_legacy(self, relpath: str, payload: dict) -> Path:
        """Plant a fake legacy preset file and return its path."""
        full = self._legacy_root / relpath
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(json.dumps(payload), encoding="utf-8")
        return full

    def test_flat_package_migration_moves_files(self):
        """Legacy data appears at the new location after migration."""
        self._write_legacy("red.json", {"_meta": {"version": 1}, "r": 255})

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        resolved = mgr.preset_dir

        self.assertTrue((resolved / "red.json").exists())
        with open(resolved / "red.json", "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["r"], 255)

    def test_per_package_migration_removes_legacy_source(self):
        """Successful migration removes the legacy source — not copy+leave.

        Locks in that ``_maybe_migrate_legacy`` uses move-semantics so
        users don't end up with two copies of every preset (one live,
        one stale in the old tilde path) after migration.
        """
        self._write_legacy("blue.json", {"b": 1})
        self._write_legacy("green.json", {"g": 1})

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        resolved = mgr.preset_dir

        # New location has both files.
        self.assertTrue((resolved / "blue.json").exists())
        self.assertTrue((resolved / "green.json").exists())
        # Legacy source is fully drained — no files left and the dir
        # itself rmdir'd.
        self.assertFalse(
            (self._legacy_root / "blue.json").exists(),
            "legacy source preserved instead of moved",
        )
        self.assertFalse((self._legacy_root / "green.json").exists())
        self.assertFalse(self._legacy_root.exists(), "empty legacy root not cleaned up")

    def test_whole_package_migrated_when_leaf_requested(self):
        """The bug fix: requesting one bridge template must bring siblings along."""
        self._write_legacy("default/foo.json", {"k": "default-foo"})
        self._write_legacy("hardsurface/bar.json", {"k": "hardsurface-bar"})

        # Request only the `default` template.
        leaf_path = f"{self.TEST_KEY}/default"
        mgr = PresetManager(preset_dir=leaf_path)
        _ = mgr.preset_dir  # trigger migration

        # Both templates should now be present under the new root.
        new_pkg = self._new_root.joinpath(*self.TEST_KEY.split("/"))
        self.assertTrue((new_pkg / "default" / "foo.json").exists())
        self.assertTrue((new_pkg / "hardsurface" / "bar.json").exists())

    def test_migration_is_idempotent(self):
        self._write_legacy("alpha.json", {"v": 1})

        mgr1 = PresetManager(preset_dir=self.TEST_KEY)
        first_dir = mgr1.preset_dir

        # Manually edit the migrated file to detect any re-copy.
        (first_dir / "alpha.json").write_text(json.dumps({"v": 2}), encoding="utf-8")

        mgr2 = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr2.preset_dir

        with open(first_dir / "alpha.json", "r", encoding="utf-8") as f:
            self.assertEqual(
                json.load(f)["v"], 2, "migration re-copied over user edits"
            )

    def test_existing_files_not_overwritten(self):
        self._write_legacy("a.json", {"src": "legacy"})

        # Pre-create new dir with a clashing name + content.
        new_pkg = self._new_root.joinpath(*self.TEST_KEY.split("/"))
        new_pkg.mkdir(parents=True, exist_ok=True)
        (new_pkg / "a.json").write_text(json.dumps({"src": "user"}), encoding="utf-8")

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir

        with open(new_pkg / "a.json", "r", encoding="utf-8") as f:
            self.assertEqual(
                json.load(f)["src"], "user", "migration overwrote a user-authored file"
            )

    def test_no_legacy_still_marks_migrated(self):
        # Legacy root does not exist. Migration should be a no-op but still
        # write the sentinel so subsequent accesses don't keep retrying.
        self.assertFalse(self._legacy_root.exists())

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir

        sentinel = pm.PresetManager._migration_sentinel_path(self.TEST_KEY)
        self.assertTrue(
            sentinel.exists(), "sentinel not written when legacy was absent"
        )

    def test_m3trik_wrapper_data_hoisted_up(self):
        """Data stranded in the interim ``<appconfig>/m3trik/presets/`` wrapper is rescued."""
        stranded_pkg = (
            self._fake_appconfig / "m3trik" / "presets" / "mayatk" / "color_manager"
        )
        stranded_pkg.mkdir(parents=True)
        (stranded_pkg / "red.json").write_text(json.dumps({"r": 255}), encoding="utf-8")

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir

        hoisted = self._new_root / "mayatk" / "color_manager" / "red.json"
        self.assertTrue(
            hoisted.exists(), f"m3trik-wrapped data not hoisted to {hoisted}"
        )
        # The empty m3trik shell should be removed.
        self.assertFalse(
            (self._fake_appconfig / "m3trik").exists(),
            "empty m3trik subtree was not cleaned up",
        )

    def test_appconfig_wrapper_data_hoisted_up(self):
        """Data at ``<appconfig>/<pkg>/`` (the Qt python/ wrapper layout) is rescued.

        This is the layout users are on right now: their presets live at
        ``<LOCALAPPDATA>/python/mayatk/...`` because Qt's AppConfigLocation
        adds an exe-name segment. After switching to GenericConfigLocation
        we need to hoist them up one level.
        """
        stranded_pkg = self._fake_appconfig / "mayatk" / "substance_bridge"
        stranded_pkg.mkdir(parents=True)
        (stranded_pkg / "matte.json").write_text(
            json.dumps({"r": 0.7}), encoding="utf-8"
        )

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir

        hoisted = self._new_root / "mayatk" / "substance_bridge" / "matte.json"
        self.assertTrue(
            hoisted.exists(), f"appconfig-wrapped data not hoisted to {hoisted}"
        )
        # The fake appconfig itself is NOT removed — it may hold other apps' data.
        self.assertTrue(self._fake_appconfig.exists())
        # The hoisted package dir under fake appconfig should be empty / gone.
        self.assertFalse(
            stranded_pkg.exists(), "source package dir not consumed by the move"
        )

    def test_appconfig_wrapper_leaves_unrelated_dirs_alone(self):
        """Non-uitk subdirs under AppConfigLocation are not touched."""
        # Plant a non-uitk dir (e.g., a fake "pip" cache) — cleanup must not
        # touch it.
        unrelated = self._fake_appconfig / "pip" / "cache"
        unrelated.mkdir(parents=True)
        (unrelated / "wheel.bin").write_text("binary-blob", encoding="utf-8")

        # Plant uitk data alongside.
        uitk_pkg = self._fake_appconfig / "mayatk" / "color_manager"
        uitk_pkg.mkdir(parents=True)
        (uitk_pkg / "red.json").write_text(json.dumps({"r": 1}), encoding="utf-8")

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir

        # Unrelated content untouched.
        self.assertTrue(
            (unrelated / "wheel.bin").exists(),
            "cleanup disturbed unrelated AppConfigLocation content",
        )
        # uitk content hoisted.
        self.assertTrue(
            (self._new_root / "mayatk" / "color_manager" / "red.json").exists()
        )

    def test_legacy_cleanup_does_not_overwrite_user_data(self):
        """Live data wins on collision; the stranded copy stays on disk."""
        stranded_dir = (
            self._fake_appconfig / "m3trik" / "presets" / "mayatk" / "color_manager"
        )
        stranded_dir.mkdir(parents=True)
        stranded_file = stranded_dir / "shared.json"
        stranded_file.write_text(json.dumps({"src": "stranded"}), encoding="utf-8")

        live_dir = self._new_root / "mayatk" / "color_manager"
        live_dir.mkdir(parents=True)
        (live_dir / "shared.json").write_text(
            json.dumps({"src": "live"}), encoding="utf-8"
        )

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir

        with open(live_dir / "shared.json", "r", encoding="utf-8") as f:
            self.assertEqual(
                json.load(f)["src"], "live", "legacy cleanup overwrote a live file"
            )
        # Collision leaves stranded data on disk for forensics; future
        # changes that delete it would silently destroy user-visible work.
        self.assertTrue(
            stranded_file.exists(), "stranded data was deleted instead of preserved"
        )

    def test_legacy_cleanup_recursive_merge(self):
        """Deep collisions don't orphan data — recursion merges at every level."""
        live_inner = self._new_root / "uitk" / "switchboard_browser" / "presets"
        live_inner.mkdir(parents=True)
        (live_inner / "keep.json").write_text(
            json.dumps({"src": "live"}), encoding="utf-8"
        )

        # Stranded data four levels deep under the m3trik wrapper.
        stranded_inner = (
            self._fake_appconfig
            / "m3trik"
            / "presets"
            / "uitk"
            / "switchboard_browser"
            / "presets"
        )
        stranded_inner.mkdir(parents=True)
        (stranded_inner / "rescue.json").write_text(
            json.dumps({"src": "stranded"}), encoding="utf-8"
        )

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir

        self.assertTrue((live_inner / "keep.json").exists())
        self.assertTrue(
            (live_inner / "rescue.json").exists(),
            "recursive merge failed to rescue deeply-nested data",
        )
        self.assertFalse(
            (self._fake_appconfig / "m3trik").exists(),
            "m3trik subtree not collapsed after recursive merge",
        )

    def test_generic_era_data_hoisted_to_wrapper(self):
        """Data at ``<generic>/<pkg>/`` (bare generic-config era) is wrapped up."""
        # User had data sitting as siblings of unrelated apps at the
        # bare GenericConfigLocation level — needs to move into the new
        # ecosystem wrapper.
        stranded_pkg = self._fake_generic / "mayatk" / "color_manager"
        stranded_pkg.mkdir(parents=True)
        (stranded_pkg / "red.json").write_text(json.dumps({"r": 255}), encoding="utf-8")

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir

        hoisted = self._new_root / "mayatk" / "color_manager" / "red.json"
        self.assertTrue(hoisted.exists(), f"generic-era data not hoisted to {hoisted}")
        # Source consumed by the move.
        self.assertFalse(stranded_pkg.exists())

    def test_pre_wrap_uitk_state_restructured_in_place(self):
        """Pre-wrap ``<new_root>/style_presets/`` becomes ``<new_root>/uitk/style_presets/``.

        Before the ecosystem-wrapper layout, ``<generic>/uitk/`` held
        uitk-package state directly. With the wrapper, ``<generic>/uitk/``
        IS the ecosystem root and uitk's own state nests inside as
        ``<generic>/uitk/uitk/``. This test verifies the in-place
        restructure happens when pre-wrap data is detected at the new
        root itself.
        """
        # Plant pre-wrap state at the new root — folders named like
        # uitk-package dirs (not known-package names).
        (self._new_root / "style_presets").mkdir(parents=True)
        (self._new_root / "style_presets" / "dark.json").write_text(
            json.dumps({"bg": "#000"}), encoding="utf-8"
        )
        (self._new_root / "hotkey_presets").mkdir()
        (self._new_root / "hotkey_presets" / "vim.json").write_text(
            json.dumps({"esc": "Esc"}), encoding="utf-8"
        )

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir

        # Both pre-wrap dirs should now live under the inner uitk/ wrapper.
        self.assertTrue(
            (self._new_root / "uitk" / "style_presets" / "dark.json").exists(),
            "pre-wrap style_presets not nested into uitk/uitk/",
        )
        self.assertTrue(
            (self._new_root / "uitk" / "hotkey_presets" / "vim.json").exists(),
            "pre-wrap hotkey_presets not nested into uitk/uitk/",
        )
        # Old locations are gone.
        self.assertFalse((self._new_root / "style_presets").exists())
        self.assertFalse((self._new_root / "hotkey_presets").exists())

    def test_husk_dirs_do_not_rebury_known_packages(self):
        """Regression: leftover husk dirs must not re-bury a placed package.

        Field repro — a freshly-saved ``mayatk/curtain`` preset vanished the
        next session. Cause: a prior wrap left behind *husk* dirs at the
        wrapper root (``style_presets/`` etc. holding only a ``.migrated``
        sentinel, no preset data). Those non-known-package names made the
        wrapper-detector return False every launch, so the wrap fired and
        relocated the *entire* correctly-placed ``mayatk/`` tree into
        ``<root>/uitk/mayatk/`` — where the live load path never looks. The
        preset wasn't deleted, just buried.

        Two invariants pin the fix: (1) data-less husks are not treated as
        pre-wrap evidence, and (2) a known-package sibling is never moved
        into the inner wrapper even if the wrap does run.
        """
        # Correct wrapper layout: inner uitk/ (uitk's own state) + a known-
        # package sibling holding a real user preset (the curtain save).
        (self._new_root / "uitk" / "style_presets").mkdir(parents=True)
        (self._new_root / "uitk" / "style_presets" / "dark.json").write_text(
            "{}", encoding="utf-8"
        )
        curtain = self._new_root / "mayatk" / "curtain"
        curtain.mkdir(parents=True)
        (curtain / "MyCurtain.json").write_text(
            json.dumps({"_meta": {"version": 1}, "s000": 29.0}), encoding="utf-8"
        )
        # Leftover husks at the root: interim sentinel only, no preset data.
        for husk in ("style_presets", "hotkey_presets", "switchboard_browser"):
            (self._new_root / husk).mkdir()
            (self._new_root / husk / ".migrated").write_text("", encoding="utf-8")

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir  # trigger migration

        # The user's preset must remain at its live location...
        self.assertTrue(
            (self._new_root / "mayatk" / "curtain" / "MyCurtain.json").exists(),
            "known-package preset reburied by a husk-triggered re-wrap",
        )
        # ...and must NOT have been relocated under the inner uitk/ wrapper.
        self.assertFalse(
            (
                self._new_root / "uitk" / "mayatk" / "curtain" / "MyCurtain.json"
            ).exists(),
            "mayatk tree buried under <root>/uitk/mayatk/",
        )

    def test_wrap_leaves_known_package_sibling_at_root(self):
        """When the wrap DOES fire, a known-package sibling stays put.

        Companion to ``test_husk_dirs_do_not_rebury_known_packages``: that one
        keeps the wrap from firing at all (husks ignored); this one forces a
        genuine fire — real pre-wrap uitk state (``style_presets/`` *with*
        data) coexisting with a freshly-placed ``mayatk/`` package — and pins
        the second half of the fix: only uitk's own pre-wrap dirs
        (``_UITK_OWN_PRE_WRAP_DIRS``) move into the inner wrapper; a package
        sibling is never relocated. Fails before that allowlist existed (mayatk
        gets dragged down into ``<root>/uitk/mayatk/``).
        """
        # Genuine pre-wrap uitk state carrying real presets -> wrap must fire.
        (self._new_root / "style_presets").mkdir(parents=True)
        (self._new_root / "style_presets" / "dark.json").write_text(
            json.dumps({"bg": "#000"}), encoding="utf-8"
        )
        # A placed known-package sibling with a user preset.
        curtain = self._new_root / "mayatk" / "curtain"
        curtain.mkdir(parents=True)
        (curtain / "keep.json").write_text(
            json.dumps({"_meta": {"version": 1}, "s000": 1.0}), encoding="utf-8"
        )

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir  # trigger migration

        # The wrap ran: uitk's own pre-wrap state nested under the inner uitk/.
        self.assertTrue(
            (self._new_root / "uitk" / "style_presets" / "dark.json").exists(),
            "pre-wrap uitk state was not nested (wrap didn't fire)",
        )
        self.assertFalse((self._new_root / "style_presets").exists())
        # ...but the known-package sibling stayed at the root, untouched.
        self.assertTrue(
            (self._new_root / "mayatk" / "curtain" / "keep.json").exists(),
            "known-package sibling dragged into the inner wrapper by the wrap",
        )
        self.assertFalse(
            (self._new_root / "uitk" / "mayatk").exists(),
            "mayatk relocated under <root>/uitk/ instead of staying at root",
        )

    def test_pre_wrap_skipped_when_already_wrapped(self):
        """If the new root already has the wrapper layout, no in-place re-wrap."""
        # New-style wrapper layout: known-package subdirs present.
        (self._new_root / "uitk" / "style_presets").mkdir(parents=True)
        (self._new_root / "uitk" / "style_presets" / "x.json").write_text(
            "{}", encoding="utf-8"
        )
        (self._new_root / "mayatk").mkdir()  # known-pkg marker

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir

        # The wrap must NOT have nested everything one more level deep.
        self.assertTrue((self._new_root / "uitk" / "style_presets" / "x.json").exists())
        self.assertFalse(
            (self._new_root / "uitk" / "uitk").exists(),
            "wrap ran on an already-wrapped layout",
        )

    def test_pre_wrap_resumes_partial_wrap(self):
        """A prior wrap that was killed mid-move is resumed on the next access.

        Without this, the strict-detector behavior, the inner ``uitk/`` subdir
        would be the only known-pkg child and a lenient detector would
        treat the dir as already-wrapped, leaving the stray sibling
        orphaned forever.
        """
        # Simulate a partial wrap: inner uitk/ already created with one
        # subdir moved in, but another sibling (style_presets) was never
        # processed before the prior run died.
        (self._new_root / "uitk" / "hotkey_presets").mkdir(parents=True)
        (self._new_root / "uitk" / "hotkey_presets" / "moved.json").write_text(
            "{}", encoding="utf-8"
        )
        (self._new_root / "style_presets").mkdir()
        (self._new_root / "style_presets" / "stuck.json").write_text(
            "{}", encoding="utf-8"
        )

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir

        # Previously-moved file still in place; orphaned sibling resumed.
        self.assertTrue(
            (self._new_root / "uitk" / "hotkey_presets" / "moved.json").exists()
        )
        self.assertTrue(
            (self._new_root / "uitk" / "style_presets" / "stuck.json").exists(),
            "partial-wrap recovery did not pick up the orphaned sibling",
        )
        self.assertFalse(
            (self._new_root / "style_presets").exists(),
            "orphaned sibling still at root after recovery",
        )

    def test_renamed_domain_carries_presets_forward(self):
        """A renamed preset domain carries the user's saved snapshots into the
        new dir (hotkey_presets -> shortcut_presets) on first ensure."""
        from uitk.managers.preset_manager import PresetManager

        old = self._new_root / "hotkey_presets"
        old.mkdir(parents=True)
        (old / "vim.json").write_text(json.dumps({"esc": "Esc"}), encoding="utf-8")

        new = self._new_root / "shortcut_presets"
        PresetManager._maybe_migrate_renamed_domain(new)

        self.assertTrue(
            (new / "vim.json").exists(),
            "renamed-domain preset not carried into the new dir",
        )
        self.assertFalse(old.exists(), "fully-carried old domain dir should be removed")

    def test_renamed_domain_never_clobbers_existing(self):
        """A preset already under the new name wins — a post-rename edit is
        never overwritten by the old domain's copy."""
        from uitk.managers.preset_manager import PresetManager

        old = self._new_root / "hotkey_presets"
        old.mkdir(parents=True)
        (old / "vim.json").write_text(json.dumps({"v": "old"}), encoding="utf-8")
        new = self._new_root / "shortcut_presets"
        new.mkdir(parents=True)
        (new / "vim.json").write_text(json.dumps({"v": "new"}), encoding="utf-8")

        PresetManager._maybe_migrate_renamed_domain(new)

        self.assertEqual(
            json.loads((new / "vim.json").read_text(encoding="utf-8"))["v"],
            "new",
            "post-rename edit was clobbered by the old domain copy",
        )

    def test_pre_wrap_drops_interim_artifacts(self):
        """``.migrated`` / ``.migration/`` at root level don't get wrapped into uitk/."""
        # Plant a real pre-wrap dir + dead-state artifacts at the same level.
        (self._new_root / "style_presets").mkdir(parents=True)
        (self._new_root / "style_presets" / "x.json").write_text("{}", encoding="utf-8")
        (self._new_root / ".migrated").write_text("[]", encoding="utf-8")
        (self._new_root / ".migration").mkdir()
        (self._new_root / ".migration" / "ghost").touch()

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir

        self.assertTrue((self._new_root / "uitk" / "style_presets" / "x.json").exists())
        # Dead-state artifacts dropped, not preserved inside the wrapper.
        self.assertFalse(
            (self._new_root / "uitk" / ".migrated").exists(),
            ".migrated artifact carried into wrapper",
        )
        self.assertFalse(
            (self._new_root / "uitk" / ".migration").exists(),
            ".migration artifact carried into wrapper",
        )
        # And not at the root level either.
        self.assertFalse((self._new_root / ".migrated").exists())
        self.assertFalse((self._new_root / ".migration").exists())

    def test_pre_wrap_and_candidate_drain_combined(self):
        """Pass 1 (wrap) and Pass 2 (drain) cooperate in the same migration.

        Realistic scenario: user has BOTH pre-wrap uitk-pkg state at the
        new root AND legacy data at an old AppConfigLocation candidate.
        Both end up correctly placed in a single first-access cycle.
        """
        # Pre-wrap state at <new_root>/style_presets/ (handled by pass 1).
        (self._new_root / "style_presets").mkdir(parents=True)
        (self._new_root / "style_presets" / "wrap.json").write_text(
            json.dumps({"src": "prewrap"}), encoding="utf-8"
        )
        # Legacy data at <fake_appconfig>/mayatk/ (handled by pass 2).
        (self._fake_appconfig / "mayatk" / "color_manager").mkdir(parents=True)
        (self._fake_appconfig / "mayatk" / "color_manager" / "hoist.json").write_text(
            json.dumps({"src": "appconfig"}), encoding="utf-8"
        )

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir

        # Pass 1 result: uitk-pkg state nested.
        self.assertTrue(
            (self._new_root / "uitk" / "style_presets" / "wrap.json").exists(),
            "pass 1 (wrap) did not run in combined scenario",
        )
        # Pass 2 result: mayatk hoisted into the wrapper sibling.
        self.assertTrue(
            (self._new_root / "mayatk" / "color_manager" / "hoist.json").exists(),
            "pass 2 (candidate drain) did not run in combined scenario",
        )

    def test_legacy_cleanup_drops_interim_state_artifacts(self):
        """Interim ``.migrated`` / ``.migration`` files don't leak up."""
        wrapper = self._fake_appconfig / "m3trik" / "presets"
        wrapper.mkdir(parents=True)
        (wrapper / ".migrated").write_text("[]", encoding="utf-8")
        (wrapper / ".migration").mkdir()
        (wrapper / ".migration" / "uitk__style_presets").touch()
        (wrapper / "mayatk").mkdir()
        (wrapper / "mayatk" / "x.json").write_text("{}", encoding="utf-8")

        mgr = PresetManager(preset_dir=self.TEST_KEY)
        _ = mgr.preset_dir

        self.assertTrue((self._new_root / "mayatk" / "x.json").exists())
        self.assertFalse(
            (self._new_root / ".migrated").exists(),
            "interim .migrated file leaked to root",
        )
        self.assertFalse(
            (self._new_root / ".migration").exists(),
            "interim .migration dir leaked to root",
        )


class TestCarryPresets(BaseTestCase):
    """``PresetManager.carry_presets``: a panel's presets follow it to another
    folder (a panel folded into another: tentacle's Unity Bridge into extapps'
    Unity Workflow), copied, never over one the target already holds.
    Added: 2026-10-31"""

    def setUp(self):
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp(prefix="uitk_carry_presets_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.src = self.tmp / "mayatk" / "unity_bridge"
        self.dst = self.tmp / "extapps" / "unity_workflow"

    def _write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_each_preset_the_target_lacks_is_copied_with_its_template(self):
        self._write(self.src / "copy_to_assets" / "hero.json", {"param_a": 1})
        self._write(self.src / "manage_scripts" / "all.json", {"param_b": 2})
        (self.src / "copy_to_assets" / ".domain").write_text("x", encoding="utf-8")
        copied = PresetManager.carry_presets(self.src, self.dst)
        self.assertEqual(
            sorted(p.relative_to(self.dst).as_posix() for p in copied),
            ["copy_to_assets/hero.json", "manage_scripts/all.json"],
        )
        self.assertEqual(
            json.loads((self.dst / "copy_to_assets" / "hero.json").read_text()),
            {"param_a": 1},
        )
        self.assertFalse((self.dst / "copy_to_assets" / ".domain").exists())
        self.assertTrue((self.src / "copy_to_assets" / "hero.json").is_file())

    def test_a_preset_the_target_holds_wins(self):
        self._write(self.src / "copy_to_assets" / "hero.json", {"param_a": 1})
        self._write(self.dst / "copy_to_assets" / "hero.json", {"param_a": 9})
        self.assertEqual(PresetManager.carry_presets(self.src, self.dst), [])
        self.assertEqual(
            json.loads((self.dst / "copy_to_assets" / "hero.json").read_text()),
            {"param_a": 9},
        )

    def test_relative_folders_resolve_under_the_presets_root(self):
        self._write(self.src / "copy_to_assets" / "hero.json", {"param_a": 1})
        with mock.patch.object(PresetManager, "get_presets_root", return_value=self.tmp):
            copied = PresetManager.carry_presets(
                Path("mayatk/unity_bridge"), "extapps/unity_workflow"
            )
        self.assertEqual(copied, [self.dst / "copy_to_assets" / "hero.json"])

    def test_a_missing_source_carries_nothing(self):
        self.assertEqual(PresetManager.carry_presets(self.src, self.dst), [])
        self.assertFalse(self.dst.exists())

    def test_renamed_templates_carry_under_their_names_now(self):
        """The app's templates renamed too (Unity Scripts: ``copy_to_assets`` is
        Send to Unity's; ``manage_scripts`` has no successor and stays behind)."""
        self._write(self.src / "copy_to_assets" / "hero.json", {"param_a": 1})
        self._write(self.src / "manage_scripts" / "all.json", {"param_b": 2})
        self._write(self.src / "kept" / "k.json", {"param_c": 3})
        copied = PresetManager.carry_presets(
            self.src,
            self.dst,
            templates={"copy_to_assets": "SendToUnity", "manage_scripts": None},
        )
        self.assertEqual(
            sorted(p.relative_to(self.dst).as_posix() for p in copied),
            ["SendToUnity/hero.json", "kept/k.json"],
        )
        self.assertFalse((self.dst / "manage_scripts").exists())


class TestSetupComboIdempotent(QtBaseTestCase):
    """Repeat ``setup()`` on a Menu parent wires ONE preset combo.

    ``setup()`` is also the re-configuration path (widgets, dirs); its
    Menu-parent branch used to add a fresh ``cmb_presets`` on every call — a
    second selector beside the first, and likewise after ``add_presets`` or a
    manual ``wire_combo`` had already produced one. The guard keys off the
    wired-combo closure (``_refresh_combo``), so any wiring route claims the
    one slot.
    """

    class _Menu:
        """Menu stand-in: ``add`` builds the real widget class, like Menu.add."""

        def __init__(self):
            self.added = []

        def add(self, widget_cls, **kwargs):
            w = widget_cls()
            for k, v in kwargs.items():
                getattr(w, k)(v)
            self.added.append(w)
            return w

        def get_items(self):
            return list(self.added)

        def objectName(self):  # a real Menu is a QWidget; wire_combo may ask
            return "probe_menu"

    def setUp(self):
        super().setUp()
        self._tmp = Path(tempfile.mkdtemp(prefix="presets_setup_"))
        self.menu = self._Menu()
        self.mgr = PresetManager(parent=self.menu)

    def tearDown(self):
        for w in self.menu.added:
            _delete_wired(w)
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().tearDown()

    def test_repeat_setup_wires_one_combo(self):
        self.mgr.setup(preset_dir=str(self._tmp))
        self.mgr.setup(preset_dir=str(self._tmp))  # re-configure, not re-add
        combos = [w for w in self.menu.added if w.objectName() == "cmb_presets"]
        self.assertEqual(len(combos), 1)

    def test_setup_respects_a_manually_wired_combo(self):
        from uitk.widgets.comboBox import ComboBox

        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        self.mgr.wire_combo(combo)
        self.mgr.setup(preset_dir=str(self._tmp))
        self.assertEqual(
            [w for w in self.menu.added if w.objectName() == "cmb_presets"], []
        )


class TestOneSelectorOnARealMenu(QtBaseTestCase):
    """A menu asked for its presets row (``add_presets``) and then configured
    (``presets.setup``) shows ONE selector, in its Menu Actions.

    ``setup`` used to add a selector of its own among the menu's items while
    the menu still built its own on first show: two rows, one preset store
    (the LOD Groups and File Converter header menus, 2026-12-13).
    """

    def setUp(self):
        super().setUp()
        from uitk.widgets.menu import Menu

        self._tmp = Path(tempfile.mkdtemp(prefix="presets_menu_"))
        self.menu = self.track_widget(Menu())
        self.field = self.track_widget(QtWidgets.QLineEdit())
        self.field.setObjectName("txt000")

    def tearDown(self):
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().tearDown()

    def _selectors(self):
        return [w for w in self.menu.findChildren(QtWidgets.QComboBox) if w.objectName() == "cmb_presets"]

    def _show(self):
        self.menu.show()
        for _ in range(5):
            QtWidgets.QApplication.processEvents()

    def test_add_presets_then_setup_shows_one_selector(self):
        self.menu.add_presets = True
        self.menu.presets.setup(preset_dir=str(self._tmp), widgets=[self.field])
        self.menu.add("QCheckBox", setText="An item", setObjectName="chk000")
        self.assertEqual(self._selectors(), [])  # the menu builds it, on first show
        self._show()
        self.assertEqual(len(self._selectors()), 1)
        self.menu.hide()
        self._show()
        self.assertEqual(len(self._selectors()), 1)

    def test_the_one_selector_loads_what_setup_configured(self):
        self.menu.add_presets = True
        self.menu.presets.setup(preset_dir=str(self._tmp), widgets=[self.field])
        self.menu.presets.scope = "explicit"
        self.field.setText("kept")
        self.assertTrue(self.menu.presets.save("Mine"))
        self._show()
        (selector,) = self._selectors()
        self.assertIn("Mine", [selector.itemText(index) for index in range(selector.count())])

    def test_setup_alone_still_adds_its_selector(self):
        self.menu.presets.setup(preset_dir=str(self._tmp), widgets=[self.field])
        self.assertEqual(len(self._selectors()), 1)

    def test_setup_then_add_presets_shows_one_selector(self):
        """The other order: the selector ``setup`` added is the one shown; the
        menu builds no second on show."""
        self.menu.presets.setup(preset_dir=str(self._tmp), widgets=[self.field])
        self.menu.add_presets = True
        self.menu.add("QCheckBox", setText="An item", setObjectName="chk000")
        self._show()
        self.assertEqual(len(self._selectors()), 1)
        self.menu.hide()
        self._show()
        self.assertEqual(len(self._selectors()), 1)

    def test_the_menus_own_selector_keeps_setups_on_loaded(self):
        """``setup(on_loaded=)`` reaches the selector the menu builds itself:
        a pick there calls it."""
        loaded = []
        self.menu.add_presets = True
        self.menu.presets.setup(
            preset_dir=str(self._tmp), widgets=[self.field], on_loaded=lambda: loaded.append(True)
        )
        self.menu.presets.scope = "explicit"
        self.field.setText("kept")
        self.assertTrue(self.menu.presets.save("Mine"))
        self._show()
        (selector,) = self._selectors()
        index = selector.findText("Mine")
        selector.setCurrentIndex(index)
        selector.activated[int].emit(index)
        self.assertEqual(loaded, [True])


class TestAMenusPresetCoversEveryField(QtBaseTestCase):
    """What a menu's grid holds is not always the field itself: an option box
    stands its container in for the field it wraps, and ``add_row`` one widget
    for several. A menu's presets read the grid, so a field given an option box
    and the Reference Manager's Include Types row were never saved (2026-12-17).
    """

    def setUp(self):
        super().setUp()
        from uitk.widgets.menu import Menu
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        OptionBoxManager.patch_common_widgets()  # what a Switchboard does
        self._tmp = Path(tempfile.mkdtemp(prefix="presets_fields_"))
        self.menu = self.track_widget(Menu())
        self.menu.add_presets = True
        self.mgr = self.menu.presets
        self.mgr.preset_dir = str(self._tmp)
        self.field = self.menu.add("QLineEdit", setObjectName="txt_suffix")

    def tearDown(self):
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().tearDown()

    def _toggle(self, name=None, **kwargs):
        """A toggle on the field: *name* puts it in the menu's presets."""
        self.field.option_box.add_toggle(
            settings_key=False, initial=False, name=name, **kwargs
        )
        return self.field.option_box.get_options()[-1]

    def _show(self):
        self.menu.show()
        for _ in range(5):
            QtWidgets.QApplication.processEvents()

    def _stored(self, name):
        data = json.loads((self._tmp / f"{name}.json").read_text(encoding="utf-8"))
        return {key: value for key, value in data.items() if key != "_meta"}

    def test_a_field_in_an_option_box_is_saved_and_loaded(self):
        self._toggle()
        self._show()
        self.assertIsNot(self.field.parentWidget(), self.menu, "wrapped")
        self.field.setText("_v01")
        self.mgr.save("Mine")
        self.assertEqual(self._stored("Mine"), {"txt_suffix": "_v01"})
        self.field.setText("")
        self.mgr.load("Mine")
        self.assertEqual(self.field.text(), "_v01")

    def test_a_named_toggle_is_saved_and_loaded_under_its_name(self):
        toggle = self._toggle(name="chk_hide_suffix")
        for shown in (False, True):  # before the box is built, and after
            if shown:
                self._show()
            toggle.set_on(True)
            self.mgr.save("Mine")
            self.assertIs(self._stored("Mine")["chk_hide_suffix"], True)
            toggle.set_on(False)
            self.mgr.load("Mine")
            self.assertTrue(toggle.is_on)

    def test_a_toggle_with_no_name_is_not_the_presets(self):
        self._toggle()
        self._show()
        self.mgr.save("Mine")
        self.assertEqual(list(self._stored("Mine")), ["txt_suffix"])

    def test_the_fields_of_a_row_are_saved_and_loaded(self):
        ma, mb = self.menu.add_row(
            [
                ("QCheckBox", {"setObjectName": "chk_ma", "setChecked": True}),
                ("QCheckBox", {"setObjectName": "chk_mb"}),
            ]
        )
        self._show()
        self.mgr.save("Mine")
        self.assertEqual(
            self._stored("Mine"), {"txt_suffix": "", "chk_ma": True, "chk_mb": False}
        )
        ma.setChecked(False)
        mb.setChecked(True)
        self.mgr.load("Mine")
        self.assertEqual((ma.isChecked(), mb.isChecked()), (True, False))

    def test_a_toggle_marks_the_active_preset_modified(self):
        toggle = self._toggle(name="chk_hide_suffix")
        self._show()
        self.mgr.save("Mine")
        self.mgr.load("Mine")
        marked = []
        self.mgr.on_modified_changed(marked.append)
        toggle.set_on(True)
        toggle.set_on(False)
        self.assertEqual(marked, [True, False])

    def test_a_load_tells_the_toggles_listener_only_unblocked(self):
        heard = []
        toggle = self._toggle(name="chk_hide_suffix", on_toggled=heard.append)
        toggle.set_on(True)
        self.mgr.save("Mine")
        toggle.set_on(False)
        heard.clear()
        self.mgr.load("Mine")
        self.assertEqual(heard, [])
        toggle.set_on(False, emit=False)
        self.mgr.load("Mine", block_signals=False)
        self.assertEqual(heard, [True])

    def test_a_stored_value_no_toggle_takes_leaves_it(self):
        toggle = self._toggle(name="chk_hide_suffix")
        (self._tmp / "Odd.json").write_text(
            json.dumps({"txt_suffix": "_v02", "chk_hide_suffix": "maybe"}),
            encoding="utf-8",
        )
        with self.assertLogs(self.mgr.logger, level="WARNING"):
            self.mgr.load("Odd")
        self.assertFalse(toggle.is_on)
        self.assertEqual(self.field.text(), "_v02")


class TestUncoveredKeyWarning(BaseTestCase):
    """``load()`` warns when the stored preset doesn't cover managed widgets.

    Overlay semantics are deliberate (a preset may set only what it cares
    about), but a preset saved before a panel gained a setting leaves that
    setting silently untouched on load — the widget keeps whatever value the
    previous preset (or session) left, with no dirty marker. The warning names
    the uncovered widgets so the drift is visible and the fix (re-save the
    preset) is obvious.
    """

    def setUp(self):
        super().setUp()
        from qtpy import QtWidgets

        self._tmp = Path(tempfile.mkdtemp(prefix="presets_uncovered_"))
        self.chk = QtWidgets.QCheckBox()
        self.chk.setObjectName("chk_a")
        self.spn = QtWidgets.QSpinBox()
        self.spn.setObjectName("spn_b")
        self.spn.setMaximum(100)
        self.mgr = PresetManager.from_widgets(
            preset_dir=str(self._tmp),
            widgets=[self.chk, self.spn],
        )

    def tearDown(self):
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().tearDown()

    def test_save_keeps_the_number_the_field_shows(self):
        """Typed and not entered: the save button takes no focus from the field."""
        self.spn.setKeyboardTracking(False)
        self.spn.lineEdit().setText("7")
        self.mgr.save("full")
        kept = json.loads((self._tmp / "full.json").read_text(encoding="utf-8"))
        self.assertEqual(kept["spn_b"], 7)

    def test_load_warns_on_uncovered_widgets(self):
        self.mgr.save("full")
        # Simulate a preset saved before spn_b existed on the panel.
        path = self._tmp / "full.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["spn_b"]
        path.write_text(json.dumps(data), encoding="utf-8")

        # DEBUG capture level so both records land: the user-facing WARNING is
        # a plain count + remedy (no objectNames — meaningless to end users);
        # the key names ride the DEBUG record for developers.
        with self.assertLogs(self.mgr.logger, level="DEBUG") as cm:
            self.mgr.load("full")
        warnings = [r for r in cm.records if r.levelname == "WARNING"]
        self.assertEqual(len(warnings), 1)
        msg = warnings[0].getMessage()
        self.assertIn("doesn't cover 1 new panel settings", msg)
        self.assertNotIn("spn_b", msg)  # names are not user-facing
        uncovered = [
            r.getMessage() for r in cm.records if "uncovered keys" in r.getMessage()
        ]
        self.assertEqual(len(uncovered), 1)
        self.assertIn("spn_b", uncovered[0])
        self.assertNotIn("chk_a", uncovered[0])

    def _save_drifted(self, name, mgr=None, **stored):
        """Save *name*, then overwrite some stored values (a settings change)."""
        mgr = mgr or self.mgr
        mgr.save(name)
        path = self._tmp / f"{name}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data.update(stored)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_a_value_that_no_longer_fits_is_skipped_not_fatal(self):
        # A setting that changed kind since the preset was saved (here a spinbox
        # that used to take text) must not abort the load half-way: the other
        # settings still apply, the misfit keeps its value, one warning says so.
        self.spn.setValue(5)
        self._save_drifted("drifted", spn_b="lots", chk_a=True)
        self.chk.setChecked(False)
        with self.assertLogs(self.mgr.logger, level="WARNING") as cm:
            applied = self.mgr.load("drifted")
        self.assertEqual(applied, 1)
        self.assertTrue(self.chk.isChecked())
        self.assertEqual(self.spn.value(), 5)
        [msg] = [r.getMessage() for r in cm.records]
        self.assertIn("can't use 1 of its settings", msg)
        self.assertIn("Re-save the preset", msg)

    def test_a_combo_index_past_its_items_is_skipped_not_blanked(self):
        from qtpy import QtWidgets

        combo = QtWidgets.QComboBox()
        combo.setObjectName("cmb_c")
        combo.addItems(["a", "b"])
        combo.setCurrentIndex(1)
        mgr = PresetManager.from_widgets(preset_dir=str(self._tmp), widgets=[combo])
        self._save_drifted("shrunk", mgr, cmb_c=5)
        with self.assertLogs(mgr.logger, level="WARNING"):
            mgr.load("shrunk")
        self.assertEqual(combo.currentIndex(), 1)

    def test_a_locked_preset_suggests_a_copy_not_a_resave(self):
        self._save_drifted("studio", spn_b="lots")
        self.mgr._store.set_info("studio", read_only=True)
        with self.assertLogs(self.mgr.logger, level="WARNING") as cm:
            self.mgr.load("studio")
        [msg] = [r.getMessage() for r in cm.records]
        self.assertIn("save a copy", msg)
        self.assertNotIn("Re-save", msg)

    def test_load_with_full_coverage_does_not_warn(self):
        import logging

        self.mgr.save("full")
        records = []

        class _Catcher(logging.Handler):
            def emit(self, record):
                records.append(record)

        handler = _Catcher(level=logging.WARNING)
        self.mgr.logger.addHandler(handler)
        try:
            self.mgr.load("full")
        finally:
            self.mgr.logger.removeHandler(handler)
        self.assertEqual(
            [r.getMessage() for r in records if "cover" in r.getMessage()], []
        )

    def test_a_preset_that_says_it_is_partial_does_not_warn(self):
        """A preset may set only what it cares about, on purpose (a shipped
        detail level that leaves a file's up axis alone). ``_meta.partial``
        says so: its load warns of no setting it leaves, and leaves it."""
        import logging

        self.spn.setValue(7)
        self.mgr.save("detail")
        path = self._tmp / "detail.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["spn_b"]
        data["_meta"]["partial"] = True
        path.write_text(json.dumps(data), encoding="utf-8")
        self.spn.setValue(42)
        records = []

        class _Catcher(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())

        handler = _Catcher(level=logging.WARNING)
        self.mgr.logger.addHandler(handler)
        try:
            self.mgr.load("detail")
        finally:
            self.mgr.logger.removeHandler(handler)
        self.assertEqual(records, [])
        self.assertEqual(self.spn.value(), 42)

    def test_unsaveable_widget_is_not_reported_as_uncovered(self):
        """A managed widget ``save`` drops must never count as schema drift.

        ``_capture_values`` keeps only non-``None``, serializable values, so a
        widget it cannot read (a button, a bare container) can never appear in
        any preset. Counting it here would warn on EVERY load, forever, and
        offer a remedy — re-save — that cannot possibly clear it.
        """
        import logging
        from qtpy import QtWidgets

        btn = QtWidgets.QPushButton()
        btn.setObjectName("b_valueless")
        mgr = PresetManager.from_widgets(
            preset_dir=str(self._tmp),
            widgets=[self.chk, self.spn, btn],
        )
        mgr.save("full")
        self.assertNotIn(
            "b_valueless", json.loads((self._tmp / "full.json").read_text())
        )

        records = []

        class _Catcher(logging.Handler):
            def emit(self, record):
                records.append(record)

        handler = _Catcher(level=logging.WARNING)
        mgr.logger.addHandler(handler)
        try:
            mgr.load("full")
        finally:
            mgr.logger.removeHandler(handler)
        self.assertEqual(
            [r.getMessage() for r in records if "cover" in r.getMessage()], []
        )


class TestBuiltinTier(QtBaseTestCase):
    """Built-in (shipped) presets layered under user presets via PresetStore.

    Uses standalone (``from_widgets``) mode with real Qt widgets so no
    MainWindow / StateManager is needed.
    """

    def setUp(self):
        super().setUp()
        from qtpy import QtWidgets

        self._tmp = Path(tempfile.mkdtemp(prefix="presets_builtin_"))
        self.builtin = self._tmp / "builtin"
        self.user = self._tmp / "user"
        self.builtin.mkdir()
        # A shipped built-in preset (objectName -> value, like save() writes).
        (self.builtin / "studio.json").write_text(
            json.dumps({"_meta": {"version": 1}, "chk_a": True, "spn_b": 5}),
            encoding="utf-8",
        )
        self.chk = QtWidgets.QCheckBox()
        self.chk.setObjectName("chk_a")
        self.spn = QtWidgets.QSpinBox()
        self.spn.setObjectName("spn_b")
        self.spn.setMaximum(100)
        self.mgr = PresetManager.from_widgets(
            preset_dir=str(self.user),
            widgets=[self.chk, self.spn],
            builtin_dir=str(self.builtin),
        )

    def tearDown(self):
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().tearDown()

    def test_builtin_listed_and_sourced(self):
        self.assertEqual(self.mgr.list(), ["studio"])
        self.assertEqual(self.mgr.source("studio"), "builtin")
        self.assertTrue(self.mgr.exists("studio"))

    def test_builtin_loads_into_widgets(self):
        self.assertEqual(self.mgr.load("studio"), 2)
        self.assertTrue(self.chk.isChecked())
        self.assertEqual(self.spn.value(), 5)

    def test_save_creates_user_preset_alongside_builtin(self):
        self.chk.setChecked(True)
        self.mgr.save("custom")
        self.assertEqual(self.mgr.list(), ["custom", "studio"])
        self.assertEqual(self.mgr.source("custom"), "user")
        self.assertEqual(self.mgr.source("studio"), "builtin")

    def test_user_preset_shadows_builtin_of_same_name(self):
        self.spn.setValue(42)
        self.mgr.save("studio")  # same name as the built-in
        self.assertEqual(self.mgr.source("studio"), "user")  # now user-sourced
        self.assertEqual(self.mgr.list().count("studio"), 1)  # still listed once
        self.spn.setValue(0)
        self.mgr.load("studio")
        self.assertEqual(self.spn.value(), 42)  # user copy won

    def test_builtin_is_read_only(self):
        # Can't delete or rename a name that exists only as a built-in.
        self.assertFalse(self.mgr.delete("studio"))
        self.assertFalse(self.mgr.rename("studio", "studio2"))
        self.assertTrue(self.mgr.exists("studio"))  # survives
        # Deleting the user shadow falls back to the built-in.
        self.mgr.save("studio")
        self.assertTrue(self.mgr.delete("studio"))
        self.assertEqual(self.mgr.source("studio"), "builtin")

    # ------------------------------------------------------------------
    # wire_combo: built-in handling in the GUI selector
    # ------------------------------------------------------------------
    def _wire_combo(self):
        """Wire a real ``ComboBox`` to ``self.mgr`` and return it.

        Adds a user preset ("custom") alongside the shipped built-in
        ("studio") so both tiers are present in the combo.
        """
        from uitk.widgets.comboBox import ComboBox

        self.mgr.save("custom")  # a user preset to contrast with the built-in
        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        self.mgr.wire_combo(combo)
        return combo

    @staticmethod
    def _menu_labels(combo):
        """Labels the ⋯-menu provider yields for the current selection.

        Built-ins yield only ``Open Folder`` (they can't be renamed/deleted);
        user presets yield ``Rename / Open Folder / Delete``.
        """
        from uitk.widgets.optionBox.options.option_menu import ContextMenuOption

        opt = combo.option_box.find_option(ContextMenuOption)
        return [label for label, _ in opt._menu_provider(combo)]

    @staticmethod
    def _menu_callback(combo, label):
        """The ⋯-menu callback bound to *label* for the current selection."""
        from uitk.widgets.optionBox.options.option_menu import ContextMenuOption

        opt = combo.option_box.find_option(ContextMenuOption)
        for lbl, cb in opt._menu_provider(combo):
            if lbl == label:
                return cb
        raise AssertionError(f"no menu item {label!r}")

    def test_wire_combo_does_not_build_menu_eagerly(self):
        # Init-perf regression: wiring a preset combo must not build the ⋯
        # menu's dropdown Menu (applying its QSS/chrome) at wrap time -- it is
        # only needed when the user opens it. Building it eagerly was a
        # measurable chunk of the redesign's added init cost under a heavy DCC
        # stylesheet.
        from uitk.widgets.optionBox.options.option_menu import ContextMenuOption

        combo = self._wire_combo()
        opt = combo.option_box.find_option(ContextMenuOption)
        self.assertIsNone(opt._menu, "the ⋯ menu was built eagerly during wire_combo")

    def test_wire_combo_menu_rows_are_clickable_and_fire(self):
        # Real-dispatch regression (not the provider-closure proxy the other
        # menu tests use): the rendered ⋯-menu rows must be clickable buttons
        # that actually run their action. Before the fix they were inert
        # QLabels (no hover, no clicked signal, callback stored as dead data),
        # so clicking Delete did nothing in the live UI.
        from uitk.widgets.optionBox.options.option_menu import ContextMenuOption

        combo = self._wire_combo()
        combo.setCurrentIndex(combo.findText("custom"))  # a deletable user preset

        opt = combo.option_box.find_option(ContextMenuOption)
        opt._show_menu()  # populate + show the real menu
        rows = opt.menu.get_items()

        self.assertTrue(rows, "menu rendered no rows")
        self.assertTrue(
            all(hasattr(r, "clicked") for r in rows),
            "⋯-menu rows are inert (not clickable buttons)",
        )
        self.assertIn("custom", self.mgr.list())
        delete_row = next(r for r in rows if r.text() == "Delete")
        delete_row.click()
        self.assertNotIn(
            "custom", self.mgr.list(), "clicking Delete did not remove the preset"
        )

    def test_wire_combo_italicises_builtins(self):
        combo = self._wire_combo()
        model = combo.model()
        items = {model.item(i).text(): model.item(i) for i in range(model.rowCount())}
        # Built-in shown italic; user preset is not. Text stays the raw name in
        # both cases so load/rename/delete still resolve.
        self.assertTrue(items["studio"].font().italic(), "built-in not italicized")
        self.assertFalse(
            items["custom"].font().italic(), "user preset wrongly italicized"
        )
        # Marking must be font-only — no item icons (they shifted the collapsed
        # display's text and pushed the dropdown arrow into the name).
        self.assertTrue(
            items["studio"].icon().isNull(), "built-in should carry no icon"
        )
        self.assertTrue(
            items["custom"].icon().isNull(), "user preset should carry no icon"
        )

    def test_wire_combo_shadowed_builtin_is_not_italicised(self):
        # A user preset that shadows a built-in of the same name is editable, so
        # it must NOT be marked read-only (italic). The batched built-in
        # detection must honor the shadow (in built-in AND in user => user),
        # matching source() semantics.
        from uitk.widgets.comboBox import ComboBox

        self.mgr.save("studio")  # user preset shadowing the built-in "studio"
        self.assertEqual(self.mgr.source("studio"), "user", "precondition: shadowed")
        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        self.mgr.wire_combo(combo)
        model = combo.model()
        item = next(
            model.item(i)
            for i in range(model.rowCount())
            if model.item(i).text() == "studio"
        )
        self.assertFalse(
            item.font().italic(),
            "a user preset shadowing a built-in must not be italicized",
        )

    def test_wire_combo_menu_hides_rename_delete_for_builtin(self):
        combo = self._wire_combo()

        combo.setCurrentIndex(combo.findText("studio"))  # built-in
        # A read-only built-in can't be renamed/deleted -> only Open is offered.
        self.assertEqual(self._menu_labels(combo), ["Open Folder"])

        combo.setCurrentIndex(combo.findText("custom"))  # user
        self.assertEqual(self._menu_labels(combo), ["Rename", "Open Folder", "Delete"])

    def test_open_folder_opens_the_preset_folder(self):
        combo = self._wire_combo()
        with mock.patch("pythontk.FileUtils.open_explorer") as opened:
            self._menu_callback(combo, "Open Folder")()
        opened.assert_called_once_with(str(self.mgr.preset_dir), logger=self.mgr.logger)

    @staticmethod
    def _toolbar_buttons(combo):
        """The option-box toolbar buttons wrapping *combo*, in layout order.

        Index 0 of the container layout is the combo; 1.. are the option
        widgets (Refresh, Save, ⋯-menu). Read through ``_LayoutItems``: an
        ``itemAt`` here would leave item wrappers behind (see
        :class:`TestComboLeavesNoStaleLayoutItems`).
        """
        from uitk.widgets._layout_items import _LayoutItems

        layout = combo.option_box.container.layout()
        return [w for w in _LayoutItems.widgets(layout) if w is not combo]

    def test_wire_combo_toolbar_is_refresh_save_menu(self):
        combo = self._wire_combo()
        btns = self._toolbar_buttons(combo)
        self.assertEqual(len(btns), 3, "toolbar = [refresh][save][menu]")
        tips = [b.toolTip() for b in btns]
        self.assertTrue(
            tips[0].startswith("Rescan"), f"button0 not Refresh: {tips[0]!r}"
        )
        self.assertTrue(tips[1].startswith("Save"), f"button1 not Save: {tips[1]!r}")
        self.assertIn("rename", tips[2].lower(), f"button2 not the menu: {tips[2]!r}")
        # All icon-only -> no visible text.
        self.assertTrue(all(b.text() == "" for b in btns), "buttons must be icon-only")

    def test_unbounded_combo_height_is_clamped(self):
        # Regression: a preset combo dropped into a *stretchy* container (a
        # menu's "Menu Actions" group via add_presets) has no vertical limit and
        # balloons — the option-box icon buttons are sized to the combo height,
        # so they became huge squares and squeezed the dropdown to nothing.
        # wire_combo pins an unbounded combo to its natural row height.
        from uitk.widgets.comboBox import ComboBox

        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        self.assertGreaterEqual(
            combo.maximumHeight(), 16777215, "combo starts unbounded"
        )
        self.mgr.wire_combo(combo)
        self.assertLess(combo.maximumHeight(), 16777215, "height left unbounded")
        self.assertEqual(
            combo.maximumHeight(), combo.minimumHeight(), "height not pinned"
        )

    def test_explicit_combo_height_is_preserved(self):
        # An in-panel caller that sets its own row height (e.g. 19px) must keep
        # it — the clamp only applies to unbounded combos.
        from uitk.widgets.comboBox import ComboBox

        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        combo.setMaximumHeight(19)
        self.mgr.wire_combo(combo)
        self.assertEqual(combo.maximumHeight(), 19, "explicit max height clobbered")

    def test_menu_is_cursor_centred_without_chrome(self):
        # The ⋯ menu (Rename / Open / Delete) is a plain action list: centered on
        # the cursor, no header / footer / apply-defaults chrome.
        from uitk.widgets.optionBox.options.option_menu import ContextMenuOption

        combo = self._wire_combo()
        opt = combo.option_box.find_option(ContextMenuOption)
        menu = opt.menu
        self.assertEqual(menu.position, "cursorPos", "menu not cursor-centered")
        self.assertFalse(menu.add_header, "menu should have no header")
        self.assertFalse(
            getattr(menu, "add_footer", False), "menu should have no footer"
        )
        self.assertFalse(menu.add_apply_button, "menu should have no apply button")
        self.assertFalse(
            menu.add_defaults_button, "menu should have no defaults button"
        )

    def _refresh_button(self, combo):
        return self._toolbar_buttons(combo)[0]

    def _save_button(self, combo):
        return self._toolbar_buttons(combo)[1]

    @staticmethod
    def _pick(combo, name):
        """Simulate a user picking *name* from the dropdown (fires load).

        Selection-load is wired to ``activated`` (user-only), so a plain
        ``setCurrentIndex`` would not load — emit ``activated`` to mimic a pick.
        """
        idx = combo.findText(name)
        combo.setCurrentIndex(idx)
        combo.activated[int].emit(idx)

    @staticmethod
    def _inline_commit(combo, text):
        """Type *text* into the editable combo and commit (as Enter would)."""
        combo.lineEdit().setText(text)
        combo.setEditable(False)  # emits on_editing_finished -> commit

    def test_wire_combo_refresh_reloads_current_preset(self):
        # Refresh re-applies the active preset's stored values to the widgets.
        from uitk.widgets.comboBox import ComboBox

        self.chk.setChecked(True)
        self.spn.setValue(42)
        self.mgr.save("custom")  # captures chk=True, spn=42

        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        self.mgr.wire_combo(combo)
        self._pick(combo, "custom")  # user pick loads -> spn 42
        self.assertEqual(self.spn.value(), 42)

        self.spn.setValue(7)  # user edits away from the preset
        self._refresh_button(combo).click()
        self.assertEqual(
            self.spn.value(), 42, "Refresh must reload the selected preset"
        )

    def test_refresh_picks_up_preset_added_to_dir_by_hand(self):
        # A preset file dropped into the dir outside the UI must show up in the
        # combo after Refresh (not only on the next wire).
        from uitk.widgets.comboBox import ComboBox

        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        self.mgr.wire_combo(combo)  # combo: ["studio"] (built-in only)
        self.assertEqual(combo.findText("manual"), -1)

        # Simulate the user copying a preset file into the dir by hand.
        (self.user / "manual.json").write_text(
            json.dumps({"_meta": {"version": 1}, "chk_a": True, "spn_b": 9}),
            encoding="utf-8",
        )
        self._refresh_button(combo).click()
        self.assertGreaterEqual(
            combo.findText("manual"),
            0,
            "Refresh must re-scan the dir for hand-added presets",
        )

    def test_refresh_drops_preset_removed_from_dir_by_hand(self):
        # A user preset deleted from the dir outside the UI must drop out of the
        # combo after Refresh, with no error even when it was the active preset.
        from uitk.widgets.comboBox import ComboBox

        self.mgr.save("custom")  # a user preset on disk
        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        self.mgr.wire_combo(combo)
        self._pick(combo, "custom")  # active -> custom
        self.assertGreaterEqual(combo.findText("custom"), 0)

        (self.user / "custom.json").unlink()  # user deletes the file by hand
        self._refresh_button(combo).click()
        self.assertEqual(
            combo.findText("custom"),
            -1,
            "Refresh must drop presets removed from the dir",
        )

    def test_wire_combo_inline_save_creates_user_preset(self):
        combo = self._wire_combo()
        self.spn.setValue(9)
        self._save_button(combo).click()  # enter inline edit
        self.assertTrue(combo.isEditable(), "Save enters inline edit mode")
        self._inline_commit(combo, "fresh")
        self.assertEqual(
            self.mgr.source("fresh"), "user", "inline Save wrote a user preset"
        )
        self.assertEqual(self.mgr.active_preset, "fresh")
        self.assertEqual(combo.currentText(), "fresh")
        self.assertFalse(self.mgr.is_modified(), "marker clean right after save")

    def _press_enter(self, combo, text):
        """Type *text* and press a real Enter: the line edit's ``returnPressed``
        makes Qt insert or select the text and emit ``activated`` before the
        combo's own key handler commits the edit."""
        from qtpy import QtCore
        from qtpy.QtTest import QTest

        combo.lineEdit().setText(text)
        QTest.keyClick(combo.lineEdit(), QtCore.Qt.Key_Return)

    def test_enter_saves_a_new_preset_without_a_false_not_found(self):
        """REGRESSION (2026-11-27, demo recording): Save, a new name, Enter
        logged ``Preset not found: <name>`` and then saved -- Enter in the
        editable combo also fires ``activated``, which loaded the unsaved name.
        Activation during an inline edit is the edit's Enter, never a pick."""
        combo = self._wire_combo()
        self.spn.setValue(9)
        self._save_button(combo).click()
        with self.assertNoLogs(self.mgr.logger, level="WARNING"):
            self._press_enter(combo, "fresh")
        self.assertEqual(self.mgr.source("fresh"), "user")
        self.assertEqual(self.mgr.active_preset, "fresh")
        self.assertEqual(combo.currentText(), "fresh")

    def test_enter_over_the_active_preset_saves_the_live_values(self):
        """The same activation, for a name already listed, LOADED the stored
        preset before the save wrote it: an overwrite-Save by Enter threw the
        user's edits away."""
        combo = self._wire_combo()  # user "custom" + builtin "studio"
        self.spn.setValue(5)
        self.mgr.save("custom")
        self._pick(combo, "custom")
        self.spn.setValue(77)  # the edit the Save is for
        self._save_button(combo).click()  # seeded with "custom"
        self._press_enter(combo, "custom")
        stored = json.loads((self.user / "custom.json").read_text(encoding="utf-8"))
        self.assertEqual(stored.get("spn_b"), 77)
        self.assertEqual(self.spn.value(), 77)

    def test_a_load_listener_hears_every_load_and_nothing_else(self):
        """``on_preset_loaded`` runs after a pick and a Refresh load, with the
        preset's stored values (keys no widget takes included); a Save by
        Enter and a failed load are no load (review 2026-11-27: a panel's
        ``activated`` listener warned about a preset the Save overwrote)."""
        combo = self._wire_combo()  # user "custom" + builtin "studio"
        heard = []
        self.mgr.on_preset_loaded(lambda name, stored: heard.append((name, stored)))
        self._pick(combo, "studio")
        self.assertEqual(heard, [("studio", {"chk_a": True, "spn_b": 5})])
        self._refresh_button(combo).click()
        self.assertEqual([name for name, _ in heard], ["studio", "studio"])
        self._save_button(combo).click()
        self._press_enter(combo, "custom")
        self.mgr.load("missing")
        self.assertEqual(len(heard), 2)

    def test_a_list_pick_during_an_inline_save_ends_it_and_loads_the_pick(self):
        """A preset picked from the list while Save's name field is open is
        the user choosing that preset instead: the edit ends uncommitted and
        the pick loads, as any pick does (review 2026-11-27: the guard that
        kept Enter from loading dropped this pick too, leaving the field on a
        preset never loaded)."""
        combo = self._wire_combo()  # user "custom" + builtin "studio"
        self.spn.setValue(1)
        self._save_button(combo).click()
        self._pick(combo, "studio")
        self.assertFalse(combo.isEditable(), "the pick ends the edit")
        self.assertIsNone(getattr(self.mgr, "_pending_preset_action", None))
        self.assertEqual(self.spn.value(), 5, "the pick loaded")
        self.assertEqual(self.mgr.active_preset, "studio")
        self.assertEqual(combo.currentText(), "studio")
        self.assertEqual(self.mgr.list(), ["custom", "studio"], "nothing saved")

    def test_an_arrow_key_in_the_save_field_keeps_the_typed_name(self):
        """Review 2026-11-27 (measured): Down in the open Save field made Qt
        step to the next preset and emit ``activated``, which loaded it and
        dropped the name being typed. The field's arrows step nothing; Enter
        then saves the typed name."""
        from qtpy import QtCore
        from qtpy.QtTest import QTest

        combo = self._wire_combo()  # user "custom" + builtin "studio"
        self.spn.setValue(3)
        self._save_button(combo).click()
        combo.lineEdit().setText("typed")
        QTest.keyClick(combo.lineEdit(), QtCore.Qt.Key_Down)
        self.assertTrue(combo.isEditable(), "the Save is still open")
        self.assertEqual(combo.lineEdit().text(), "typed")
        self.assertEqual(self.spn.value(), 3, "nothing loaded")
        QTest.keyClick(combo.lineEdit(), QtCore.Qt.Key_Return)
        self.assertEqual(self.mgr.source("typed"), "user")

    def test_a_list_pick_during_an_inline_rename_renames_nothing(self):
        combo = self._wire_combo()
        self._pick(combo, "custom")
        self._menu_callback(combo, "Rename")()
        self._pick(combo, "studio")
        self.assertFalse(combo.isEditable())
        self.assertTrue(self.mgr.exists("custom"), "the rename never ran")
        self.assertEqual(self.mgr.active_preset, "studio")

    def test_enter_renames_without_a_false_not_found(self):
        combo = self._wire_combo()
        self._pick(combo, "custom")
        self._menu_callback(combo, "Rename")()
        with self.assertNoLogs(self.mgr.logger, level="WARNING"):
            self._press_enter(combo, "renamed")
        self.assertTrue(self.mgr.exists("renamed"))
        self.assertFalse(self.mgr.exists("custom"))

    def test_wire_combo_inline_rename_moves_user_preset(self):
        combo = self._wire_combo()  # has user "custom" + builtin "studio"
        self._pick(combo, "custom")
        rename_cb = self._menu_callback(combo, "Rename")
        rename_cb()  # begin inline rename, seeded with "custom"
        self.assertTrue(combo.isEditable())
        self.assertEqual(combo.lineEdit().text(), "custom")
        self._inline_commit(combo, "renamed")
        self.assertTrue(self.mgr.exists("renamed"))
        self.assertFalse(self.mgr.exists("custom"))
        self.assertEqual(combo.currentText(), "renamed")

    # A file name loses punctuation, so the list shows "WebXR (preview)" as
    # "WebXR _preview_"; a name typed with punctuation must still select the
    # preset it saved or renamed, not drop the combo to its placeholder.
    def test_inline_save_under_a_name_with_punctuation_selects_it(self):
        combo = self._wire_combo()
        self._save_button(combo).click()
        self._inline_commit(combo, "WebXR (preview)")
        self.assertEqual(combo.currentText(), "WebXR _preview_")
        self.assertEqual(self.mgr.active_preset, "WebXR _preview_")
        self.assertFalse(self.mgr.is_modified())

    def test_inline_rename_to_a_name_with_punctuation_keeps_it_selected(self):
        combo = self._wire_combo()  # has user "custom" + builtin "studio"
        self._pick(combo, "custom")
        self._menu_callback(combo, "Rename")()
        self._inline_commit(combo, "custom (v2)")
        self.assertEqual(combo.currentText(), "custom _v2_")
        self.assertEqual(self.mgr.active_preset, "custom _v2_")

    def test_saving_over_the_active_preset_by_its_typed_name_clears_the_marker(self):
        from uitk.widgets.comboBox import ComboBox

        self.mgr.save("draft (v2)")
        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        self.mgr.wire_combo(combo)
        self._pick(combo, "draft _v2_")
        self.spn.setValue(13)
        self.assertTrue(self.mgr.is_modified())
        self.mgr.save("draft (v2)")  # the name as typed, not the listed stem
        self.assertFalse(self.mgr.is_modified())
        self.assertEqual(combo.current_text_suffix, "")

    def test_inline_save_cancelled_by_focus_out_does_not_overwrite(self):
        """Backstop for the accidental-overwrite report: an inline Save edit that
        ends via focus-out (what an involuntary popup hide does to the field)
        must NOT commit — the active preset's file is left untouched even though
        the field was pre-filled with that preset's own name.

        Pairs with ``Menu`` hide-on-leave's focus guard (which keeps the popup
        open mid-edit in the first place): the guard prevents the hide, this
        proves the commit path stays inert if a hide happens anyway."""
        from qtpy import QtGui, QtCore

        combo = self._wire_combo()  # user "custom" + builtin "studio"
        self.spn.setValue(5)
        self.mgr.save("custom")  # custom.json now holds spn_b == 5
        self._pick(combo, "custom")  # active -> custom

        self._save_button(combo).click()  # inline Save, seeded with "custom"
        self.assertTrue(combo.isEditable())
        self.assertEqual(combo.lineEdit().text(), "custom")

        self.spn.setValue(99)  # a value a stray commit would clobber "custom" with
        # Simulate the popup hiding and stealing focus from the line edit.
        combo.focusOutEvent(QtGui.QFocusEvent(QtCore.QEvent.FocusOut))

        self.assertFalse(combo.isEditable(), "focus-out should exit edit mode")
        stored = json.loads((self.user / "custom.json").read_text(encoding="utf-8"))
        self.assertEqual(
            stored.get("spn_b"),
            5,
            "focus-out cancel overwrote the active preset with the in-progress value",
        )

    # ------------------------------------------------------------------
    # active-preset memory + modified ("dirty") marker
    # ------------------------------------------------------------------
    def test_active_preset_persists_across_managers(self):
        # Loading records the active preset in the .active sidecar; a fresh
        # manager over the same dirs reads it back (cross-session restore).
        self.mgr.load("studio")
        self.assertEqual(self.mgr.active_preset, "studio")
        mgr2 = PresetManager.from_widgets(
            preset_dir=str(self.user),
            widgets=[self.chk, self.spn],
            builtin_dir=str(self.builtin),
        )
        self.assertEqual(mgr2.active_preset, "studio")

    def test_wire_combo_restores_selection_without_applying_values(self):
        # The crux of idea 1: restoring the *selection* must NOT re-apply the
        # preset values (widgets restore themselves from session state).
        from uitk.widgets.comboBox import ComboBox

        self.mgr.load("studio")  # active -> studio; chk True, spn 5
        self.chk.setChecked(False)
        self.spn.setValue(0)  # stand-in for separately-restored session values

        mgr2 = PresetManager.from_widgets(
            preset_dir=str(self.user),
            widgets=[self.chk, self.spn],
            builtin_dir=str(self.builtin),
        )
        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        mgr2.wire_combo(combo)

        self.assertEqual(combo.currentText(), "studio")  # selection restored
        self.assertFalse(self.chk.isChecked())  # values untouched
        self.assertEqual(self.spn.value(), 0)
        # The restored values diverge from the preset -> dirty marker shows.
        self.assertTrue(mgr2.is_modified())
        self.assertEqual(combo.current_text_suffix, " *")

    def test_modified_marker_set_on_edit_and_cleared_on_refresh(self):
        from uitk.widgets.comboBox import ComboBox

        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        self.mgr.wire_combo(combo)
        self._pick(combo, "studio")  # load -> spn 5
        self.assertFalse(self.mgr.is_modified())
        self.assertEqual(combo.current_text_suffix, "")

        self.spn.setValue(7)  # edit -> change signal auto-updates the marker
        self.assertTrue(self.mgr.is_modified())
        self.assertEqual(combo.current_text_suffix, " *")

        self._refresh_button(combo).click()  # revert
        self.assertEqual(self.spn.value(), 5)
        self.assertFalse(self.mgr.is_modified())
        self.assertEqual(combo.current_text_suffix, "")

    def test_modified_marker_cleared_on_save_over_active(self):
        from uitk.widgets.comboBox import ComboBox

        self.mgr.save("draft")  # a user preset to make active
        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        self.mgr.wire_combo(combo)
        self._pick(combo, "draft")
        self.spn.setValue(13)
        self.assertTrue(self.mgr.is_modified())
        # Saving over the active preset bakes the edit -> marker clears.
        self.mgr.save("draft")
        self.assertFalse(self.mgr.is_modified())
        self.assertEqual(combo.current_text_suffix, "")

    def test_refresh_reloads_active_even_when_index_is_minus_one(self):
        # Regression for the live "Refresh does nothing" bug: after a session
        # restore the combo index can be -1 while the active preset is known.
        # The old index-based Refresh no-oped; it must key off active_preset.
        from uitk.widgets.comboBox import ComboBox

        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        self.mgr.wire_combo(combo)
        self._pick(combo, "studio")  # active -> studio
        self.spn.setValue(7)
        combo.blockSignals(True)
        combo.setCurrentIndex(-1)  # simulate post-restore / no visible selection
        combo.blockSignals(False)
        self.assertEqual(combo.currentIndex(), -1)

        self._refresh_button(combo).click()
        self.assertEqual(self.spn.value(), 5)  # restored despite index -1

    def test_wire_combo_placeholder_when_no_active(self):
        from uitk.widgets.comboBox import ComboBox

        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        self.mgr.wire_combo(combo)  # nothing loaded -> no active preset
        self.assertEqual(combo.currentIndex(), -1)
        self.assertEqual(combo.placeholderText(), "Presets…")

    def test_delete_active_clears_pointer_and_marker(self):
        from uitk.widgets.comboBox import ComboBox

        self.mgr.save("draft")
        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        self.mgr.wire_combo(combo)
        self._pick(combo, "draft")
        self.assertEqual(self.mgr.active_preset, "draft")
        self._menu_callback(combo, "Delete")()
        self.assertIsNone(self.mgr.active_preset)
        self.assertEqual(combo.current_text_suffix, "")
        self.assertEqual(combo.currentIndex(), -1)


class TestSemanticPresetMode(QtBaseTestCase):
    """``value_provider`` / ``value_applier`` mode: presets keyed by semantic
    name (not widget ``objectName``), shared with a headless CLI's PresetStore.

    No Qt widgets involved -- the callbacks own the (de)serialization, so the
    same JSON a CLI runner reads round-trips through the GUI manager.
    """

    def setUp(self):
        super().setUp()
        self._tmp = Path(tempfile.mkdtemp(prefix="presets_semantic_"))
        self.builtin = self._tmp / "builtin"
        self.user = self._tmp / "user"
        self.builtin.mkdir()
        # A shipped built-in run-template (semantic keys, like the CLI writes).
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
        # Stand-in for a panel's live param values + an applied-into sink.
        self.live = {"align_downscale": 1, "depth_filter": "mild", "face_count": "high"}
        self.applied: dict = {}

        def applier(data):
            self.applied = dict(data)
            return len(data)

        self.mgr = PresetManager(
            preset_dir=str(self.user),
            builtin_dir=str(self.builtin),
            value_provider=lambda: dict(self.live),
            value_applier=applier,
        )

    def tearDown(self):
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().tearDown()

    def test_builtin_loads_via_applier_without_meta(self):
        n = self.mgr.load("specular")
        self.assertEqual(n, 2)
        # The applier sees the semantic payload, with `_meta` already stripped.
        self.assertEqual(
            self.applied, {"align_downscale": 2, "depth_filter": "moderate"}
        )
        self.assertNotIn("_meta", self.applied)

    def test_a_load_listener_hears_a_semantic_load(self):
        """``on_preset_loaded`` from the ``value_applier`` exit, once."""
        heard = []
        self.mgr.on_preset_loaded(lambda name, stored: heard.append((name, stored)))
        self.mgr.load("specular")
        self.assertEqual(
            heard, [("specular", {"align_downscale": 2, "depth_filter": "moderate"})]
        )

    def test_a_raising_load_listener_breaks_no_load_and_is_said(self):
        """A broken listener costs the load nothing and says so at WARNING
        (review 2026-11-27: at DEBUG a panel's broken listener was invisible)."""

        def broken(name, stored):
            raise RuntimeError("listener boom")

        self.mgr.on_preset_loaded(broken)
        with self.assertLogs(self.mgr.logger, level="WARNING") as caught:
            self.assertEqual(self.mgr.load("specular"), 2)
        self.assertIn("listener boom", "\n".join(caught.output))
        self.assertEqual(self.mgr.active_preset, "specular")

    def test_a_load_listener_cannot_change_the_loaded_baseline(self):
        """A listener gets its own copy, nested values included: appending to
        a stored list changed the active snapshot, and the modified marker
        read against it (review 2026-11-27)."""
        self.live["paths"] = ["a"]
        self.mgr.save("nested")
        self.mgr.on_preset_loaded(lambda name, stored: stored["paths"].append("z"))
        self.mgr.load("nested")
        self.assertEqual(self.mgr._active_snapshot["paths"], ["a"])
        self.assertFalse(self.mgr.is_modified())

    def test_save_writes_provider_payload_to_user_tier(self):
        path = self.mgr.save("custom")
        self.assertEqual(self.mgr.source("custom"), "user")
        on_disk = json.loads(Path(path).read_text(encoding="utf-8"))
        # Provider keys persisted; `_meta` added by the manager.
        self.assertEqual(on_disk["align_downscale"], 1)
        self.assertEqual(on_disk["depth_filter"], "mild")
        self.assertEqual(on_disk["face_count"], "high")
        self.assertIn("_meta", on_disk)

    def test_round_trip_save_then_load(self):
        self.mgr.save("custom")
        # Change live values; loading the saved preset must drive the applier
        # back to the captured snapshot.
        self.live.update(align_downscale=8, depth_filter="aggressive")
        self.mgr.load("custom")
        self.assertEqual(self.applied["align_downscale"], 1)
        self.assertEqual(self.applied["depth_filter"], "mild")
        self.assertEqual(self.applied["face_count"], "high")

    def test_user_preset_shadows_builtin_semantic(self):
        self.live = {"align_downscale": 4}
        self.mgr.save("specular")  # same name as the built-in
        self.assertEqual(self.mgr.source("specular"), "user")
        self.mgr.load("specular")
        self.assertEqual(self.applied, {"align_downscale": 4})  # user copy won

    def test_combo_lists_both_tiers(self):
        # wire_combo / list() are tier-aware and unchanged by semantic mode.
        self.live = {"align_downscale": 4}
        self.mgr.save("custom")
        self.assertEqual(self.mgr.list(), ["custom", "specular"])

    # ------------------------------------------------------------------
    # active-preset + modified marker (semantic mode)
    # ------------------------------------------------------------------
    def _shared_state_mgr(self):
        """A manager whose applier drives the same dict the provider reads.

        Mirrors a real panel: applying a preset updates the param widgets that
        ``value_provider`` then reports, so ``is_modified`` is meaningful.
        """
        state = dict(self.live)

        def applier(data):
            for k, v in data.items():
                if k in state:
                    state[k] = v
            return len(data)

        mgr = PresetManager(
            preset_dir=str(self.user),
            builtin_dir=str(self.builtin),
            value_provider=lambda: dict(state),
            value_applier=applier,
        )
        return mgr, state

    @staticmethod
    def _refresh_button(combo):
        """The Refresh button (first option-box toolbar button)."""
        from uitk.widgets._layout_items import _LayoutItems

        return _LayoutItems.widget_at(combo.option_box.container.layout(), 1)

    def test_semantic_active_persists_across_managers(self):
        mgr, state = self._shared_state_mgr()
        mgr.load("specular")
        self.assertEqual(mgr.active_preset, "specular")
        mgr2 = PresetManager(
            preset_dir=str(self.user),
            builtin_dir=str(self.builtin),
            value_provider=lambda: dict(state),
            value_applier=lambda d: len(d),
        )
        self.assertEqual(mgr2.active_preset, "specular")

    def test_semantic_is_modified_tracks_edits(self):
        mgr, state = self._shared_state_mgr()
        mgr.load("specular")  # state -> align 2, depth moderate
        self.assertFalse(mgr.is_modified())
        state["align_downscale"] = 9  # edit away from the preset
        self.assertTrue(mgr.is_modified())
        # Saving over the active preset rebaselines -> clean again.
        mgr.save("specular")
        self.assertFalse(mgr.is_modified())

    def test_nested_non_serializable_value_dropped_not_crash_on_save(self):
        """A provider value that is a container holding a nested
        non-JSON-serializable element (e.g. a set inside a dict) must be
        dropped by the capture gate, not passed through to ``_store.save`` where
        ``json.dumps(..., indent=4)`` (no ``default=str``) would raise an
        uncaught ``TypeError`` and abort the save.

        Regression: ``_is_serializable`` used to check only the top-level type,
        so a dict/list/tuple passed regardless of its contents -- letting
        ``is_modified`` (which tolerates via ``default=str``) and ``save``
        disagree about what is serializable.
        """
        # The helper now actually attempts json.dumps rather than a shallow
        # type check: a dict carrying a nested set is rejected...
        self.assertFalse(pm.PresetManager._is_serializable({"tags": {1, 2}}))
        self.assertFalse(pm.PresetManager._is_serializable([Path("x")]))
        # ...while genuinely serializable containers still pass.
        self.assertTrue(pm.PresetManager._is_serializable({"n": [1, 2, 3]}))
        self.assertTrue(pm.PresetManager._is_serializable((1, "a", 2.0)))

        # A save whose live payload carries a nested non-serializable value must
        # not raise -- the offending key is silently dropped, serializable
        # siblings survive to disk.
        self.live = {"align_downscale": 1, "opts": {"tags": {1, 2}}}
        path = self.mgr.save("custom")  # must not raise TypeError
        on_disk = json.loads(Path(path).read_text(encoding="utf-8"))
        self.assertEqual(on_disk["align_downscale"], 1)
        self.assertNotIn("opts", on_disk)

    def test_semantic_refresh_discards_edits_even_when_index_minus_one(self):
        from uitk.widgets.comboBox import ComboBox

        mgr, state = self._shared_state_mgr()
        combo = ComboBox()
        self.addCleanup(_delete_wired, combo)
        mgr.wire_combo(combo)
        idx = combo.findText("specular")
        combo.setCurrentIndex(idx)
        combo.activated[int].emit(idx)  # user pick loads
        state["align_downscale"] = 9
        combo.blockSignals(True)
        combo.setCurrentIndex(-1)
        combo.blockSignals(False)
        self._refresh_button(combo).click()
        self.assertEqual(state["align_downscale"], 2)  # restored from preset

    # ------------------------------------------------------------------
    # modified_value_provider: cheaper capture for the dirty-check only
    # ------------------------------------------------------------------
    def test_modified_value_provider_used_only_for_dirty_check(self):
        """``is_modified`` uses the cheaper ``modified_value_provider``; ``save``
        still uses the full ``value_provider``. This is the seam that lets the
        hotkey editor test 'modified' against only the loaded UIs yet save a
        complete snapshot of every UI.
        """
        full_calls, cheap_calls = [], []
        state = {"align_downscale": 2, "depth_filter": "moderate"}

        def full_provider():
            full_calls.append(1)
            return dict(state)

        def cheap_provider():
            cheap_calls.append(1)
            return {"align_downscale": state["align_downscale"]}  # subset

        mgr = PresetManager(
            preset_dir=str(self.user),
            builtin_dir=str(self.builtin),
            value_provider=full_provider,
            value_applier=lambda d: len(d),
            modified_value_provider=cheap_provider,
        )
        mgr.load("specular")  # baseline = {align_downscale: 2, depth_filter: moderate}
        full_calls.clear()
        cheap_calls.clear()

        # Dirty-check goes through the cheap provider only.
        self.assertFalse(mgr.is_modified())
        self.assertEqual(cheap_calls, [1])
        self.assertEqual(full_calls, [], "is_modified must not call the full provider")

        # An edit visible to the cheap subset flips the marker (still no full call).
        state["align_downscale"] = 9
        full_calls.clear()
        cheap_calls.clear()
        self.assertTrue(mgr.is_modified())
        self.assertEqual(full_calls, [])

        # Save captures via the FULL provider (complete snapshot).
        full_calls.clear()
        mgr.save("specular")
        self.assertTrue(full_calls, "save must capture via the full value_provider")

    def test_is_modified_falls_back_to_value_provider(self):
        """With no ``modified_value_provider``, ``is_modified`` uses ``value_provider``."""
        calls = []
        state = {"align_downscale": 2, "depth_filter": "moderate"}
        mgr = PresetManager(
            preset_dir=str(self.user),
            builtin_dir=str(self.builtin),
            value_provider=lambda: (calls.append(1), dict(state))[1],
            value_applier=lambda d: len(d),
        )
        mgr.load("specular")
        calls.clear()
        mgr.is_modified()
        self.assertEqual(calls, [1], "is_modified falls back to value_provider")


class TestCaptureScope(BaseTestCase):
    """Per-instance capture ``scope`` + ``include`` / ``exclude`` filtering.

    Drives the standalone value path (the fake window has no ``state``) so the
    scope-selection and name-filter logic is exercised without a real
    ``StateManager`` / registered widgets. End-to-end StateManager integration
    for the real scene_exporter window is covered by a live-Maya probe.
    """

    class _FakeWindow:
        """Stands in for a uitk ``MainWindow``.

        Exposes ``widgets`` (the registered set) and ``state`` (``None`` here, so
        the standalone value path is exercised). ``state`` being present is what
        marks it as a window-parent to ``PresetManager._resolve_window``.
        """

        def __init__(self, widgets):
            self.widgets = set(widgets)
            self.state = None

        def objectName(self):  # liveness probe in PresetManager._resolve_window
            return "FakeWindow"

    class _FakeMenu:
        """Stands in for a uitk ``Menu``: ``get_items`` + ``owner_window``."""

        def __init__(self, items, window):
            self._items = list(items)
            self._window = window

        def get_items(self):
            return list(self._items)

        def owner_window(self):
            return self._window

    def setUp(self):
        super().setUp()
        from qtpy import QtWidgets

        self._tmp = Path(tempfile.mkdtemp(prefix="presets_scope_"))

        def _mk(cls, name, restore=True, **attrs):
            w = cls()
            w.setObjectName(name)
            w.restore_state = restore
            self.addCleanup(w.deleteLater)
            for k, v in attrs.items():
                getattr(w, k)(v)
            return w

        # Menu-hosted widgets (registered in the window's set in production).
        self.menu_chk = _mk(QtWidgets.QCheckBox, "menu_chk")
        # Panel widgets — what a menu-scoped preset misses today.
        self.panel_chk = _mk(QtWidgets.QCheckBox, "panel_chk")
        self.panel_txt = _mk(QtWidgets.QLineEdit, "panel_txt")
        self.path_txt = _mk(QtWidgets.QLineEdit, "path_txt")  # to be excluded
        # A non-restorable widget must never be captured in window scope.
        self.transient = _mk(QtWidgets.QCheckBox, "transient", restore=False)

        self.window = self._FakeWindow(
            [
                self.menu_chk,
                self.panel_chk,
                self.panel_txt,
                self.path_txt,
                self.transient,
            ]
        )
        self.menu = self._FakeMenu([self.menu_chk], self.window)

    def tearDown(self):
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().tearDown()

    def _mgr(self, scope="auto"):
        mgr = PresetManager(parent=self.menu, preset_dir=str(self._tmp / "u"))
        mgr.scope = scope
        return mgr

    @staticmethod
    def _names(widgets):
        return {w.objectName() for w in widgets}

    def test_auto_scope_is_menu_only_for_a_menu_parent(self):
        # Regression guard: existing add_presets callers (reference_manager,
        # color_manager) stay menu-scoped under the default.
        mgr = self._mgr("auto")
        self.assertEqual(self._names(mgr._get_widgets()), {"menu_chk"})

    def test_window_scope_captures_panel_and_menu_widgets(self):
        mgr = self._mgr("window")
        # Whole window minus the non-restorable transient.
        self.assertEqual(
            self._names(mgr._get_widgets()),
            {"menu_chk", "panel_chk", "panel_txt", "path_txt"},
        )

    def test_menu_scope_is_explicitly_menu_only(self):
        mgr = self._mgr("menu")
        self.assertEqual(self._names(mgr._get_widgets()), {"menu_chk"})

    def test_exclude_drops_named_widget(self):
        mgr = self._mgr("window")
        mgr.exclude("path_txt")
        self.assertNotIn("path_txt", self._names(mgr._get_widgets()))
        self.assertIn("panel_chk", self._names(mgr._get_widgets()))

    def test_exclude_accepts_widget_instances(self):
        mgr = self._mgr("window")
        mgr.exclude(self.path_txt)
        self.assertNotIn("path_txt", self._names(mgr._get_widgets()))

    def test_include_is_an_allowlist(self):
        mgr = self._mgr("window")
        mgr.include("panel_chk")
        self.assertEqual(self._names(mgr._get_widgets()), {"panel_chk"})

    def test_window_scope_round_trip_restores_panel_widgets(self):
        mgr = self._mgr("window")
        mgr.exclude("path_txt")
        self.panel_chk.setChecked(True)
        self.panel_txt.setText("hello")
        self.path_txt.setText("C:/machine/specific")
        mgr.save("tmpl")

        # Mutate everything, then load the template back.
        self.panel_chk.setChecked(False)
        self.panel_txt.setText("")
        self.path_txt.setText("C:/other")
        mgr.load("tmpl")

        self.assertTrue(self.panel_chk.isChecked())  # restored
        self.assertEqual(self.panel_txt.text(), "hello")  # restored
        self.assertEqual(self.path_txt.text(), "C:/other")  # excluded, untouched

    def test_value_filter_only_applies_to_explicit_window_scope(self):
        # Back-compat guard: the legacy auto/MainWindow path
        # (``PresetManager(parent=window)`` — MainWindow.presets, curtain) must
        # keep its restore_state-only set; only explicit "window" scope drops
        # non-value widgets. Else those tools' saved presets silently change.
        from qtpy import QtWidgets

        btn = QtWidgets.QPushButton()
        btn.setObjectName("btn_action")
        btn.restore_state = True
        self.addCleanup(btn.deleteLater)
        win = self._FakeWindow([self.panel_chk, btn])
        mgr = PresetManager(parent=win, preset_dir=str(self._tmp / "u2"))

        # auto + window parent -> MainWindow mode, NO value-type filter.
        self.assertEqual(mgr.scope, "auto")
        self.assertIn("btn_action", self._names(mgr._get_widgets()))

        # explicit window scope -> value-type filter drops the button.
        mgr.scope = "window"
        names = self._names(mgr._get_widgets())
        self.assertNotIn("btn_action", names)
        self.assertIn("panel_chk", names)

    def test_invalid_scope_rejected(self):
        mgr = self._mgr("auto")
        with self.assertRaises(ValueError):
            mgr.scope = "everything"


class TestQtInternalsExcludedFromPresets(QtBaseTestCase):
    """A window-scoped preset must not capture Qt's internal spin-box editor.

    Every ``QAbstractSpinBox`` names its editor ``qt_spinbox_lineedit``, so
    capturing them wrote one arbitrary field's text into the preset under a
    name that, on load, an arbitrary OTHER spin box's editor received (the
    widget map keeps a single winner). ``_window_candidates`` sources the
    registered widget set, so the exclusion is inherited from
    ``MainWindow.register_widget``'s ``qt_`` guard — pinned here because this is
    the contract preset callers depend on, whichever way that set is sourced.
    """

    def setUp(self):
        super().setUp()
        from qtpy import QtWidgets
        from test_mainwindow import MockSwitchboard
        from uitk.widgets.mainWindow import MainWindow

        self._tmp = Path(tempfile.mkdtemp(prefix="presets_qt_internal_"))
        sb = MockSwitchboard()
        # Looked up by resolved derived_type (a class), not by name.
        sb.default_signals[QtWidgets.QDoubleSpinBox] = "valueChanged"
        sb.default_signals[QtWidgets.QLineEdit] = "textChanged"

        self.window = self.track_widget(MainWindow("PresetQtInternals", sb))
        central = QtWidgets.QWidget()
        QtWidgets.QVBoxLayout(central)
        self.window.setCentralWidget(central)
        for name in ("s000", "s011"):
            box = QtWidgets.QDoubleSpinBox()
            box.setObjectName(name)
            central.layout().addWidget(box)
        self.window.register_children()

    def tearDown(self):
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().tearDown()

    def test_window_scope_captures_the_fields_but_not_their_editors(self):
        mgr = PresetManager(parent=self.window, preset_dir=str(self._tmp / "u"))
        mgr.scope = "window"

        names = {w.objectName() for w in mgr._get_widgets()}

        self.assertIn("s000", names)
        self.assertIn("s011", names)
        self.assertNotIn("qt_spinbox_lineedit", names)


class TestLoadPersistsSessionState(BaseTestCase):
    """MainWindow (``StateManager``) path: loading a preset persists the applied
    values to QSettings so the active preset survives to the next session.

    Regression for "the template is active in the combo but its widget values
    aren't restored next session": the bulk apply was fully suppressed, so the
    loaded preset never became session state and the next session restored the
    stale *pre-load* values while the active-name sidecar still pointed at the
    template. Previously this state path was only exercised by a live-Maya probe.
    """

    def setUp(self):
        super().setUp()
        from qtpy import QtCore
        from uitk.managers.state_manager import StateManager

        self._tmp = Path(tempfile.mkdtemp(prefix="preset_session_"))
        self.user = self._tmp / "user"
        self.user.mkdir(parents=True)
        (self.user / "unity_basic.json").write_text(
            json.dumps({"_meta": {"version": 1}, "chk_a": True, "spn_b": 5}),
            encoding="utf-8",
        )
        self.store = QtCore.QSettings(
            str(self._tmp / "state.ini"), QtCore.QSettings.IniFormat
        )
        self.sm = StateManager(self.store)

    def tearDown(self):
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().tearDown()

    def _make_widgets(self):
        from qtpy import QtWidgets

        chk = QtWidgets.QCheckBox()
        chk.setObjectName("chk_a")
        chk.restore_state = True
        chk.derived_type = QtWidgets.QCheckBox
        chk.default_signals = lambda: "toggled"
        spn = QtWidgets.QSpinBox()
        spn.setObjectName("spn_b")
        spn.setMaximum(100)
        spn.restore_state = True
        spn.derived_type = QtWidgets.QSpinBox
        spn.default_signals = lambda: "valueChanged"
        self.addCleanup(chk.deleteLater)
        self.addCleanup(spn.deleteLater)
        return chk, spn

    def _mgr(self, widgets):
        mgr = PresetManager(preset_dir=str(self.user), widgets=widgets)
        mgr.state = self.sm  # MainWindow mode
        return mgr

    def _seed_manual_state(self, chk, spn):
        chk.setChecked(False)
        spn.setValue(0)
        self.sm.save(chk)
        self.sm.save(spn)

    def test_load_writes_applied_values_to_qsettings(self):
        chk, spn = self._make_widgets()
        mgr = self._mgr([chk, spn])
        self._seed_manual_state(chk, spn)  # store holds the stale 0
        mgr.load("unity_basic")
        # The applied value is now the persisted session state, not the stale 0.
        self.assertEqual(int(self.store.value("spn_b/valueChanged")), 5)

    def test_load_does_not_leak_block_signals_attribute(self):
        """load() must not permanently stamp ``block_signals_on_restore`` onto
        a widget that never had it (module default False) -- doing so silently
        suppresses slot execution on every future restore."""
        chk, spn = self._make_widgets()
        mgr = self._mgr([chk, spn])
        self._seed_manual_state(chk, spn)
        self.assertFalse(hasattr(chk, "block_signals_on_restore"))
        self.assertFalse(hasattr(spn, "block_signals_on_restore"))

        mgr.load("unity_basic")

        self.assertFalse(
            hasattr(chk, "block_signals_on_restore"),
            "load() leaked block_signals_on_restore onto a widget that never had it",
        )
        self.assertFalse(hasattr(spn, "block_signals_on_restore"))

    def test_load_preserves_preexisting_block_signals_attribute(self):
        """A widget that opted in keeps its own value after a load."""
        chk, spn = self._make_widgets()
        chk.block_signals_on_restore = True
        mgr = self._mgr([chk, spn])
        self._seed_manual_state(chk, spn)

        mgr.load("unity_basic")

        self.assertTrue(getattr(chk, "block_signals_on_restore"))
        self.assertFalse(hasattr(spn, "block_signals_on_restore"))

    def test_active_template_restores_in_next_session(self):
        chk, spn = self._make_widgets()
        mgr = self._mgr([chk, spn])
        self._seed_manual_state(chk, spn)
        mgr.load("unity_basic")
        self.store.sync()

        # Next session: fresh widgets restore from QSettings; name from sidecar.
        chk2, spn2 = self._make_widgets()
        self.sm.load(chk2)
        self.sm.load(spn2)
        mgr2 = self._mgr([chk2, spn2])
        self.assertEqual(mgr2.active_preset, "unity_basic")
        self.assertTrue(chk2.isChecked())
        self.assertEqual(spn2.value(), 5)

    def test_manual_edit_after_load_coexists_with_template(self):
        chk, spn = self._make_widgets()
        mgr = self._mgr([chk, spn])
        self._seed_manual_state(chk, spn)
        mgr.load("unity_basic")  # chk True, spn 5
        spn.setValue(9)
        self.sm.save(spn)  # the change signal does this in production
        self.store.sync()

        chk2, spn2 = self._make_widgets()
        self.sm.load(chk2)
        self.sm.load(spn2)
        self.assertTrue(chk2.isChecked())  # template value survived
        self.assertEqual(spn2.value(), 9)  # manual edit survived

    def test_window_scope_adopts_state_and_persists(self):
        """The actual scene_exporter path (not a proxy): a *menu-parented*,
        ``scope="window"`` manager adopts the window's ``StateManager`` during
        ``_get_widgets`` and persists the loaded preset to it."""

        class _Win:
            def __init__(self, widgets, state):
                self.widgets = set(widgets)
                self.state = state

            def objectName(self):
                return "scene_exporter"

        class _Menu:
            def __init__(self, window):
                self._window = window

            def get_items(self):
                return []

            def owner_window(self):
                return self._window

        chk, spn = self._make_widgets()
        win = _Win([chk, spn], self.sm)
        mgr = PresetManager(parent=_Menu(win), preset_dir=str(self.user))
        mgr.scope = "window"
        self.assertIsNone(mgr.state)  # not adopted until a scope resolve

        self._seed_manual_state(chk, spn)  # stale 0 in the store
        mgr.load("unity_basic")

        self.assertIs(mgr.state, self.sm)  # adopted via window scope
        self.assertEqual(int(self.store.value("spn_b/valueChanged")), 5)  # persisted

    def test_a_value_that_no_longer_fits_is_skipped_not_fatal(self):
        # The MainWindow twin of TestUncoveredKeyWarning's: here StateManager
        # writes the widgets, and a value it can't use (text a spin box can't
        # read, an index past a shrunk list) must count as skipped -- one
        # warning -- not pass silently as applied.
        from qtpy import QtWidgets

        chk, spn = self._make_widgets()
        cmb = QtWidgets.QComboBox()
        cmb.setObjectName("cmb_c")
        cmb.addItems(["a", "b"])
        cmb.setCurrentIndex(1)
        cmb.restore_state = True
        cmb.derived_type = QtWidgets.QComboBox
        cmb.default_signals = lambda: "currentIndexChanged"
        self.addCleanup(cmb.deleteLater)
        spn.setValue(5)
        (self.user / "drifted.json").write_text(
            json.dumps(
                {"_meta": {"version": 1}, "chk_a": True, "spn_b": "lots", "cmb_c": 7}
            ),
            encoding="utf-8",
        )
        mgr = self._mgr([chk, spn, cmb])
        with self.assertLogs(mgr.logger, level="WARNING") as cm:
            applied = mgr.load("drifted")
        self.assertEqual(applied, 1)
        self.assertTrue(chk.isChecked())
        self.assertEqual(spn.value(), 5)
        self.assertEqual(cmb.currentIndex(), 1)
        [msg] = [r.getMessage() for r in cm.records]
        self.assertIn("can't use 2 of its settings", msg)
        self.assertIn("Re-save the preset", msg)


class TestLockedPresetsInCombo(QtBaseTestCase):
    """A preset locked in the Preset Editor, seen from its panel's selector.

    Drives the real combo (toolbar buttons, the ⋯-menu provider, inline commit,
    popup) under a presets root redirected to ``tests/temp_tests/``.
    """

    KEY = "uitk_test/locked_tool"

    def setUp(self):
        super().setUp()
        import pythontk as ptk
        from qtpy import QtWidgets
        from uitk.widgets.comboBox import ComboBox

        self.root = (
            Path(__file__).parent / "temp_tests" / f"locked_{self._testMethodName}"
        )
        shutil.rmtree(self.root, ignore_errors=True)
        self.root.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        patcher = mock.patch.dict(os.environ, {PRESETS_ROOT_ENV_VAR: str(self.root)})
        patcher.start()
        self.addCleanup(patcher.stop)

        self.chk = QtWidgets.QCheckBox()
        self.chk.setObjectName("chk_a")
        self.mgr = PresetManager.from_widgets(preset_dir=self.KEY, widgets=[self.chk])
        self.mgr.save("a")
        self.mgr.save("b")
        self.combo = ComboBox()
        self.addCleanup(_delete_wired, self.combo)
        self.mgr.wire_combo(self.combo)
        self.lib = ptk.PresetLibrary()

    def lock(self, name):
        self.lib.set_read_only([self.lib.entry(self.KEY, name)])
        return PresetManager.notify([self.KEY])

    def select(self, name):
        self.combo.setCurrentIndex(self.combo.findText(name))

    def test_key_is_the_store_folder_under_the_root(self):
        self.assertEqual(self.mgr.key, self.KEY)

    def test_notify_refreshes_the_open_combo_with_a_lock_mark(self):
        self.assertGreaterEqual(self.lock("a"), 1)
        item = self.combo.model().item(self.combo.findText("a"))
        self.assertTrue(item.font().italic())
        self.assertIn("locked", item.toolTip())
        self.assertFalse(
            self.combo.model().item(self.combo.findText("b")).font().italic()
        )

    def test_notify_leaves_other_stores_alone(self):
        self.assertEqual(PresetManager.notify(["uitk_test/some_other_tool"]), 0)

    def test_a_locked_preset_offers_no_rename_or_delete(self):
        self.lock("a")
        self.select("a")
        self.assertEqual(TestBuiltinTier._menu_labels(self.combo), ["Open Folder"])
        self.select("b")
        self.assertEqual(
            TestBuiltinTier._menu_labels(self.combo),
            ["Rename", "Open Folder", "Delete"],
        )

    def test_save_on_a_locked_preset_seeds_a_free_copy_name(self):
        self.lock("a")
        self.select("a")
        TestBuiltinTier._toolbar_buttons(self.combo)[1].click()
        self.assertEqual(self.combo.lineEdit().text(), "a copy")

    def test_typing_a_locked_name_keeps_it_and_redirects_to_the_copy(self):
        self.lock("a")
        before = self.mgr._store.path("a").read_bytes()
        self.select("b")
        TestBuiltinTier._toolbar_buttons(self.combo)[1].click()
        TestBuiltinTier._inline_commit(self.combo, "a")
        self.assertEqual(self.mgr._store.path("a").read_bytes(), before)
        self.assertEqual(self.combo.lineEdit().text(), "a copy")  # re-seeded
        TestBuiltinTier._inline_commit(self.combo, "a copy")
        self.assertTrue(self.mgr.exists("a copy"))

    def test_programmatic_save_over_a_locked_preset_raises(self):
        import pythontk as ptk

        self.lock("a")
        with self.assertRaises(ptk.PresetReadOnlyError):
            self.mgr.save("a")

    def test_opening_the_dropdown_lists_presets_saved_elsewhere(self):
        import pythontk as ptk

        # Another process (or the Preset Editor) writes into the same store.
        ptk.PresetStore("locked_tool", user_dir=self.mgr.preset_dir).save(
            "c", {"chk_a": True}
        )
        self.assertEqual(self.combo.findText("c"), -1)
        self.combo.showPopup()
        self.addCleanup(self.combo.hidePopup)
        self.assertNotEqual(self.combo.findText("c"), -1)


class TestHiddenPresetsInCombo(QtBaseTestCase):
    """A preset hidden in the Preset Editor, seen from its panel's selector.

    Hidden means gone from the dropdown, not from disk -- built-ins included --
    except the preset the panel is on, which a hide never blanks.
    """

    KEY = "uitk_test/hidden_tool"

    def setUp(self):
        super().setUp()
        import pythontk as ptk
        from qtpy import QtWidgets
        from uitk.widgets.comboBox import ComboBox

        base = Path(__file__).parent / "temp_tests" / f"hidden_{self._testMethodName}"
        self.root, self.builtin = base / "root", base / "shipped"
        shutil.rmtree(base, ignore_errors=True)
        self.root.mkdir(parents=True)
        self.builtin.mkdir()
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        (self.builtin / "stock.json").write_text(
            json.dumps(
                {"_meta": {"version": 1, "description": "The shipped default."}},
            ),
            encoding="utf-8",
        )
        patcher = mock.patch.dict(os.environ, {PRESETS_ROOT_ENV_VAR: str(self.root)})
        patcher.start()
        self.addCleanup(patcher.stop)

        self.chk = QtWidgets.QCheckBox()
        self.chk.setObjectName("chk_a")
        self.mgr = PresetManager.from_widgets(
            preset_dir=self.KEY, widgets=[self.chk], builtin_dir=str(self.builtin)
        )
        self.mgr.save("a")
        self.mgr.save("b")
        self.combo = ComboBox()
        self.addCleanup(_delete_wired, self.combo)
        self.mgr.wire_combo(self.combo)
        self.lib = ptk.PresetLibrary()

    def items(self):
        return [self.combo.itemText(i) for i in range(self.combo.count())]

    def hide(self, name, flag=True):
        self.lib.set_hidden([self.lib.entry(self.KEY, name)], flag)
        PresetManager.notify([self.KEY])

    def tip(self, name):
        return self.combo.model().item(self.combo.findText(name)).toolTip()

    def test_a_hidden_preset_leaves_the_dropdown_but_not_the_disk(self):
        self.assertEqual(self.items(), ["a", "b", "stock"])
        self.hide("b")
        self.hide("stock")
        self.assertEqual(self.items(), ["a"])
        self.assertTrue(self.mgr.exists("b") and self.mgr.exists("stock"))
        self.hide("stock", False)
        self.assertEqual(self.items(), ["a", "stock"])

    def test_the_active_preset_stays_listed_while_hidden(self):
        self.mgr.active_preset = "b"
        self.mgr.refresh_combo()
        self.hide("b")
        self.assertEqual(self.items(), ["a", "b", "stock"])
        self.assertEqual(self.combo.currentText(), "b")
        # The user moves on: the next look at the list no longer offers it.
        TestBuiltinTier._pick(self.combo, "a")
        self.combo.showPopup()
        self.addCleanup(self.combo.hidePopup)
        self.assertEqual(self.items(), ["a", "stock"])

    def test_opening_the_dropdown_drops_a_preset_hidden_elsewhere(self):
        self.lib.set_hidden([self.lib.entry(self.KEY, "a")])  # no notify
        self.assertIn("a", self.items())
        self.combo.showPopup()
        self.addCleanup(self.combo.hidePopup)
        self.assertNotIn("a", self.items())

    def test_the_item_tooltip_shows_the_description(self):
        self.lib.set_description([self.lib.entry(self.KEY, "a")], "For hero shots.")
        PresetManager.notify([self.KEY])
        self.assertIn("For hero shots.", self.tip("a"))
        self.assertIn("The shipped default.", self.tip("stock"))
        self.assertIn("built-in", self.tip("stock"))
        self.assertEqual(self.tip("b"), "")


class TestComboLeavesNoStaleLayoutItems(QtBaseTestCase):
    """Deleting a wired preset combo leaves no layout-item wrapper registered.

    PySide's ``QLayout.itemAt`` parents the item it returns to the layout's
    wrapper, so the item's wrapper outlives the item: when the combo is
    deleted, Qt deletes the option box's ``QWidgetItem`` for it natively and
    shiboken keeps the wrapper registered at the freed address. The next C++
    object allocated there resolves to that ``QWidgetItem``. Here that was the
    next wired combo's own children, handed to ``CustomStyle.pixelMetric`` as
    its ``widget`` (a native fault when passed on: the intermittent exit 139
    in ``TestLockedPresetsInCombo``'s setUp), and its style, handed to
    ``StyleSheet.repolish_tree`` (``AttributeError: 'QWidgetItem' object has no
    attribute 'unpolish'``).
    """

    def setUp(self):
        super().setUp()
        from qtpy import QtWidgets

        root = Path(__file__).parent / "temp_tests" / f"stale_{self._testMethodName}"
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        patcher = mock.patch.dict(os.environ, {PRESETS_ROOT_ENV_VAR: str(root)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.chk = self.track_widget(QtWidgets.QCheckBox())
        self.chk.setObjectName("chk_a")
        self.mgr = PresetManager.from_widgets(
            preset_dir="uitk_test/stale_items", widgets=[self.chk]
        )
        self.mgr.save("a")

    @staticmethod
    def _item_wrappers():
        """Every registered wrapper of a layout item that is not a layout."""
        from qtpy import QtWidgets, shiboken

        return [
            w
            for w in shiboken.getAllValidWrappers()
            if isinstance(w, QtWidgets.QLayoutItem)
            and not isinstance(w, QtWidgets.QLayout)
        ]

    def test_deleting_the_combo_leaves_no_item_wrapper_at_a_freed_address(self):
        from qtpy import QtCore, shiboken
        from uitk.widgets.comboBox import ComboBox

        before = self._item_wrappers()  # held, so no id below can be reused
        known = {id(w) for w in before}
        combo = ComboBox()
        container = self.track_widget(self.mgr.wire_combo(combo))
        # Every path the option box walks its own layout on: the wrap itself,
        # an enabled-state sync, and a show.
        combo.setEnabled(False)
        combo.setEnabled(True)
        container.hide()
        container.show()
        combo.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)

        layout = container.layout()
        live = set()
        for i in range(layout.count()):
            item = layout.itemAt(i)  # itemAt on purpose: the live items' addresses
            live.add(shiboken.getCppPointer(item)[0])
        stale = [
            type(w).__name__
            for w in self._item_wrappers()
            if id(w) not in known and shiboken.getCppPointer(w)[0] not in live
        ]
        self.assertEqual(
            stale,
            [],
            "a layout item's wrapper is still registered after Qt deleted the "
            "item; the next object allocated at that address resolves to it",
        )


if __name__ == "__main__":
    unittest.main()
