# !/usr/bin/python
# coding=utf-8
"""Unit tests for SwitchboardBrowser.

Covers:
- Model lists all registry entries (loaded and unloaded)
- Tag computation (filename + source + XML) without loading
- Search: scope switching, comma-delimited terms, glob support
- Tag chip AND-filter
- Hide system: per-UI, per-tag; visible/hidden/all modes
- on_ui_registered triggers row insertion
- on_ui_tags_changed triggers row refresh
- Browser is not added to switchboard registry/loaded_ui (self-exclusion)
- Launch button label switches between Launch and Focus based on visibility
"""

import os
import tempfile
import unittest
from unittest.mock import patch

from conftest import QtBaseTestCase, QtWait, setup_qt_application, write_ui_file

app = setup_qt_application()

from qtpy import QtCore, QtGui, QtWidgets
from uitk.handlers.ui_handler import UiHandler
from uitk.switchboard import Switchboard
from uitk.widgets.editors.switchboard_browser import (
    SwitchboardBrowser,
    SwitchboardBrowserModel,
    SHOW_VISIBLE,
    SHOW_HIDDEN,
    SHOW_ALL,
    SCOPE_NAME,
    SCOPE_TAGS,
    SCOPE_BOTH,
    PERSISTENCE_STICKY,
    PERSISTENCE_TRANSIENT,
    PERSISTENCE_CONTEXT,
    PERSISTENCE_DEFAULT,
)


ALPHA_DESCRIPTION = (
    "Pose and key the alpha rig, with a long tail that a narrow column elides."
)


class BrowserBase(QtBaseTestCase):
    EDITORS = False  # list the bundled editors' rows too

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        write_ui_file(
            os.path.join(self.dir, "alpha.ui"),
            "alpha",
            "anim,rig",
            description=ALPHA_DESCRIPTION,
        )
        write_ui_file(os.path.join(self.dir, "beta.ui"), "beta", "anim")
        write_ui_file(os.path.join(self.dir, "gamma.ui"), "gamma", "")
        # Fresh settings namespace per test to avoid cross-test pollution.
        # ``clear()`` removes the keys so first-time defaults take effect on
        # the next read (setting them to None would store None and override
        # the default).
        #
        # ``EDITORS`` off: these suites pin the rows of REGISTERED UIs, so the
        # bundled editors' rows (``EditorHandler``) are opted out here and
        # covered by the suites that turn it on.
        self.sb = Switchboard(
            ui_source=self.dir,
            log_level="WARNING",
            handlers=None if self.EDITORS else {"editor": None},
        )
        self.sb.settings.branch("ui_browser").clear()
        self.browser = SwitchboardBrowser(self.sb)
        # Match production: the browser is meant to be shown. When hidden,
        # the optimization in ``_defer_full_refresh`` short-circuits the
        # row-widget rebuild — that's correct for the "browser is closed"
        # case but would make tests of post-signal updates fail since the
        # test harness never opens a window.
        self.browser.resize(500, 300)
        self.browser.show()
        QtWidgets.QApplication.processEvents()

    def tearDown(self):
        # Disconnect any signal-driven slots that would fire on parent
        # destruction and reach into the (about-to-be-deleted) browser.
        try:
            self.sb.on_ui_tags_changed.disconnect()
        except (RuntimeError, TypeError):
            pass
        # Drop the browser cleanly: detach from any parent layout, then
        # schedule deletion, then DRAIN the Qt event queue so the deferred
        # delete fires inside tearDown rather than piling up across tests.
        # Without the drain, processEvents() inside a later test fires every
        # accumulated deleteLater plus its own — under PySide6 + offscreen
        # QPA this overwhelms Qt's event dispatch and segfaults inside C++
        # event filters that touch a not-quite-dead widget. Repeated
        # processEvents() calls flush DeferredDelete events fully.
        self.browser.setParent(None)
        self.browser.deleteLater()
        self.sb.deleteLater()
        for _ in range(3):
            QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 50)
        self.tmp.cleanup()
        super().tearDown()

    def proxy_names(self):
        m = self.browser._proxy
        return [m.index(i, 0).data() for i in range(m.rowCount())]


class ModelListsRegistry(BrowserBase):
    def test_lists_all_entries(self):
        self.assertEqual(self.browser._model.rowCount(), 3)
        self.assertEqual(sorted(self.browser._model._names), ["alpha", "beta", "gamma"])

    def test_tags_without_loading(self):
        self.assertEqual(self.browser._model._all_tags_for("alpha"), {"anim", "rig"})
        self.assertEqual(self.browser._model._all_tags_for("beta"), {"anim"})
        self.assertEqual(self.browser._model._all_tags_for("gamma"), set())
        # None of the UIs should be loaded just because the model listed them
        self.assertEqual(len(list(self.sb.loaded_ui.values())), 0)

    def test_unique_tags(self):
        self.assertEqual(self.browser._model.all_unique_tags(), ["anim", "rig"])


class SearchScope(BrowserBase):
    def test_search_substring_with_explicit_wildcards(self):
        # Strict matching: a substring search needs explicit * wildcards.
        self.browser._search.setText("*alph*")
        self.browser._apply_filter()
        self.assertEqual(self.proxy_names(), ["alpha"])

    def test_search_bare_term_is_exact(self):
        # A bare term matches exactly — so a partial name against the
        # name+tags haystack finds nothing without wildcards.
        self.browser._search.setText("alph")
        self.browser._apply_filter()
        self.assertEqual(self.proxy_names(), [])

    def test_search_comma_delimited(self):
        self.browser._search.setText("*alph*, *bet*")
        self.browser._apply_filter()
        self.assertEqual(self.proxy_names(), ["alpha", "beta"])

    def test_search_explicit_glob(self):
        self.browser._search.setText("a*")
        self.browser._apply_filter()
        self.assertEqual(self.proxy_names(), ["alpha"])

    def test_scope_tags_only(self):
        self.browser.set_search_scope(SCOPE_TAGS)
        self.browser._search.setText("*rig*")
        self.browser._apply_filter()
        self.assertEqual(self.proxy_names(), ["alpha"])

    def test_scope_name_only_excludes_tag_match(self):
        self.browser.set_search_scope(SCOPE_NAME)
        self.browser._search.setText("*anim*")
        self.browser._apply_filter()
        self.assertEqual(self.proxy_names(), [])

    def test_scope_both(self):
        self.browser.set_search_scope(SCOPE_BOTH)
        self.browser._search.setText("*anim*")
        self.browser._apply_filter()
        # alpha and beta both have anim tag; haystack=name+tags so both match
        self.assertEqual(self.proxy_names(), ["alpha", "beta"])

    def test_search_inline_negation_excludes(self):
        # "!term" inside the field carves out an inline exclusion: keep the anim
        # rows but drop alpha. Proves the FilterOption ->
        # filter_list(negate_prefix=...) wiring end-to-end.
        self.browser.set_search_scope(SCOPE_BOTH)
        self.browser._search.setText("*anim*, !*alpha*")
        self.browser._apply_filter()
        self.assertEqual(self.proxy_names(), ["beta"])


class TagChipFilter(BrowserBase):
    def test_chip_and_filter(self):
        # Activate "rig" chip — only alpha has it
        self.browser._on_chip_toggled("rig", True)
        self.assertEqual(self.proxy_names(), ["alpha"])

    def test_two_chips_and(self):
        self.browser._on_chip_toggled("anim", True)
        self.browser._on_chip_toggled("rig", True)
        # AND: only alpha has both
        self.assertEqual(self.proxy_names(), ["alpha"])


class HideSystem(BrowserBase):
    def _set_show_mode(self, mode):
        # uitk's custom ComboBox.setCurrentText is decorated with
        # @Signals.blockSignals to suppress in-flight emissions, so
        # programmatic text-set won't fire currentTextChanged. Real user
        # interaction goes through setCurrentIndex (no decorator), which
        # is what we mimic here.
        idx = self.browser._show.findText(mode)
        self.browser._show.setCurrentIndex(idx)

    def test_hide_ui(self):
        self.browser._toggle_hide_ui("alpha", hide=True)
        self.assertEqual(self.proxy_names(), ["beta", "gamma"])
        # Switch to hidden mode
        self._set_show_mode(SHOW_HIDDEN)
        self.assertEqual(self.proxy_names(), ["alpha"])

    def test_hide_by_tag(self):
        self.browser._toggle_hide_tag("anim", hide=True)
        # alpha and beta both have anim tag → hidden
        self.assertEqual(self.proxy_names(), ["gamma"])
        self._set_show_mode(SHOW_HIDDEN)
        self.assertEqual(sorted(self.proxy_names()), ["alpha", "beta"])

    def test_show_all(self):
        self.browser._toggle_hide_ui("alpha", hide=True)
        self._set_show_mode(SHOW_ALL)
        self.assertEqual(self.proxy_names(), ["alpha", "beta", "gamma"])

    def test_unhide_all(self):
        self.browser._toggle_hide_ui("alpha", hide=True)
        self.browser._toggle_hide_tag("anim", hide=True)
        self.browser._on_unhide_all()
        self.assertEqual(self.browser.hidden_uis, set())
        self.assertEqual(self.browser.hidden_tags, set())
        self.assertEqual(self.proxy_names(), ["alpha", "beta", "gamma"])

    def test_persistence_across_reinstantiation(self):
        self.browser._toggle_hide_ui("alpha", hide=True)
        # Re-instantiate browser with the same switchboard (shares settings)
        self.browser.deleteLater()
        self.browser = SwitchboardBrowser(self.sb)
        self.assertIn("alpha", self.browser.hidden_uis)


class LiveSignalUpdates(BrowserBase):
    def test_on_ui_registered_inserts_row(self):
        with tempfile.TemporaryDirectory() as d2:
            write_ui_file(os.path.join(d2, "delta.ui"), "delta", "new_tag")
            self.sb.register(ui_location=d2)
        self.assertIn("delta", self.browser._model._names)

    def test_on_ui_tags_changed_refreshes(self):
        path = self.sb.registry.ui_registry.get(
            filename="alpha", return_field="filepath"
        )
        self.sb.save_ui_tags(path, ["fresh"])
        self.assertEqual(self.browser._model._all_tags_for("alpha"), {"fresh"})

    def test_chip_set_updates_on_tag_change(self):
        # Add a brand-new tag to a UI; the chip filter row must surface it.
        path = self.sb.registry.ui_registry.get(
            filename="gamma", return_field="filepath"
        )
        self.sb.save_ui_tags(path, ["brand_new"])
        # Force the deferred refresh to run synchronously
        QtWidgets.QApplication.processEvents()
        self.assertIn("brand_new", self.browser._chip_buttons)

    def test_chip_set_drops_orphaned_tag(self):
        # Remove the only UI carrying a tag; chip should disappear.
        path = self.sb.registry.ui_registry.get(
            filename="alpha", return_field="filepath"
        )
        self.sb.save_ui_tags(path, [])  # alpha had anim+rig, now nothing
        # beta still has anim, so anim chip remains; rig must drop
        QtWidgets.QApplication.processEvents()
        self.assertNotIn("rig", self.browser._chip_buttons)
        self.assertIn("anim", self.browser._chip_buttons)


class SelfExclusion(BrowserBase):
    def test_browser_not_in_loaded_ui(self):
        self.assertNotIn("switchboard_browser", list(self.sb.loaded_ui.keys()))

    def test_browser_not_in_registry(self):
        names = self.sb.registry.ui_registry.get("filename") or []
        self.assertNotIn("switchboard_browser", names)


class FilterEnableToggle(BrowserBase):
    def test_filter_disabled_ignores_text_query(self):
        # alpha matches "*alph*" while the search filter is enabled
        self.browser._search.setText("*alph*")
        self.browser._apply_filter()
        self.assertEqual(self.proxy_names(), ["alpha"])
        # Disable the search filter — text query should be ignored
        self.browser._search_filter.set_on(False)
        self.assertEqual(self.proxy_names(), ["alpha", "beta", "gamma"])
        # Re-enable — query takes effect again
        self.browser._search_filter.set_on(True)
        self.assertEqual(self.proxy_names(), ["alpha"])

    def test_filter_enabled_persists(self):
        self.browser._search_filter.set_on(False)
        self.assertFalse(
            self.sb.settings.branch("ui_browser").value("search.filter_enabled", True)
        )

    def test_disabling_filter_ignores_inline_exclusion(self):
        # An inline !exclusion is part of the text filter, so toggling the
        # filter off reveals everything (the exclusion stops applying too).
        self.browser._search.setText("!*alph*")
        self.browser._apply_filter()
        self.assertEqual(self.proxy_names(), ["beta", "gamma"])
        self.browser._search_filter.set_on(False)
        self.assertEqual(self.proxy_names(), ["alpha", "beta", "gamma"])

    def test_chip_filter_still_applies_when_text_filter_disabled(self):
        # Hide-by-tag and chip filters operate independently of the text filter
        self.browser._search_filter.set_on(False)
        self.browser._on_chip_toggled("rig", True)  # only alpha has rig
        self.assertEqual(self.proxy_names(), ["alpha"])


class LaunchDefaults(BrowserBase):
    def test_marking_menu_style_defaults(self):
        # Frameless / Translucent / Restore-geometry default ON.
        self.assertTrue(self.browser._cb_frameless.isChecked())
        self.assertTrue(self.browser._cb_translucent.isChecked())
        self.assertTrue(self.browser._cb_restore.isChecked())
        # On-top defaults ON so the launched UI shares the browser's
        # z-class — otherwise the on-top browser covers it.
        self.assertTrue(self.browser._cb_on_top.isChecked())
        # No "Start pinned" option — pinning is the launched window's own
        # header concern, replaced here by an explicit hide button.
        self.assertFalse(hasattr(self.browser, "_cb_pinned"))

    def test_theme_combobox_lists_registered_themes(self):
        from uitk.themes.style_sheet import StyleSheet

        items = [
            self.browser._cmb_theme.itemText(i)
            for i in range(self.browser._cmb_theme.count())
        ]
        # Every theme registered with StyleSheet must appear in the combobox
        for theme_name in StyleSheet.themes:
            self.assertIn(theme_name, items)
        # Default theme is "dark"
        self.assertEqual(self.browser._cmb_theme.currentText(), "dark")


class InlineExclude(BrowserBase):
    """Exclusion via the single search field's ``!term`` syntax (no exclude row)."""

    def test_exclude_substring_drops_matches(self):
        self.browser._search.setText("!*alph*")
        self.browser._apply_filter()
        self.assertEqual(self.proxy_names(), ["beta", "gamma"])

    def test_exclude_glob(self):
        self.browser._search.setText("!a*")
        self.browser._apply_filter()
        self.assertEqual(self.proxy_names(), ["beta", "gamma"])

    def test_exclude_combined_with_include(self):
        # Include anything containing 'a'; exclude beta — all in one field.
        self.browser._search.setText("*a*, !*beta*")
        self.browser._apply_filter()
        self.assertEqual(self.proxy_names(), ["alpha", "gamma"])


class LaunchParenting(BrowserBase):
    def test_launched_ui_is_reparented_to_switchboard_parent(self):
        # Give the switchboard a parent (acts as the host DCC main window).
        # Switchboard inherits from QObject; setParent works.
        host = QtWidgets.QWidget()
        host.setObjectName("host_main_window")
        self.sb.setParent(host)
        try:
            # Launch alpha
            idx = self.browser._proxy.index(0, 0)
            self.browser._view.setCurrentIndex(idx)
            self.browser._on_action_clicked()
            QtWidgets.QApplication.processEvents()
            ui = self.sb.loaded_ui.alpha
            self.assertIs(ui.parent(), host)
        finally:
            ui.hide()
            host.deleteLater()


class DoubleClickLaunch(BrowserBase):
    """The footer Launch/Focus button was removed. Launching is now done via
    the per-row icon (or a double-click on the name column), so any
    integration tests that previously poked the button must drive the
    double-click path instead."""

    def test_double_click_on_name_column_launches(self):
        idx = self.browser._proxy.index(0, 0)  # alpha, name column
        self.browser._view.setCurrentIndex(idx)
        # Simulate the doubleClicked signal payload
        self.browser._on_double_click(idx)
        QtWidgets.QApplication.processEvents()
        self.assertIn("alpha", self.sb.loaded_ui)
        self.sb.loaded_ui.alpha.hide()

    def test_double_click_on_tags_column_does_not_launch(self):
        # Tags column is for inline edit; the double-click must not launch.
        idx = self.browser._proxy.index(0, SwitchboardBrowserModel.COL_TAGS)
        self.browser._on_double_click(idx)
        QtWidgets.QApplication.processEvents()
        self.assertNotIn("alpha", self.sb.loaded_ui)


class TableLayout(BrowserBase):
    def test_model_has_five_columns(self):
        self.assertEqual(
            self.browser._model.columnCount(), SwitchboardBrowserModel.COLUMN_COUNT
        )
        self.assertEqual(self.browser._model.columnCount(), 5)

    def test_tags_column_is_editable(self):
        idx = self.browser._model.index(0, SwitchboardBrowserModel.COL_TAGS)
        self.assertTrue(bool(self.browser._model.flags(idx) & QtCore.Qt.ItemIsEditable))

    def test_name_column_is_not_editable(self):
        idx = self.browser._model.index(0, SwitchboardBrowserModel.COL_NAME)
        self.assertFalse(
            bool(self.browser._model.flags(idx) & QtCore.Qt.ItemIsEditable)
        )


class InlineTagEdit(BrowserBase):
    def test_set_data_writes_tags_to_ui_file(self):
        # alpha had file tags {"foo"}; rewrite via setData on the tags column
        idx = self.browser._model.index(0, SwitchboardBrowserModel.COL_TAGS)
        self.assertTrue(
            self.browser._model.setData(idx, "alpha_tag, beta_tag", QtCore.Qt.EditRole)
        )
        # File should now contain those tags
        path = self.sb.registry.ui_registry.get(
            filename="alpha", return_field="filepath"
        )
        from xml.etree import ElementTree as _ET

        widget = _ET.parse(path).getroot().find("widget")
        prop = next(
            p for p in widget.findall("property") if p.get("name") == "uitk_tags"
        )
        tags = {t.strip() for t in prop.find("string").text.split(",")}
        self.assertEqual(tags, {"alpha_tag", "beta_tag"})

    def test_set_data_rejects_non_tags_columns(self):
        idx = self.browser._model.index(0, SwitchboardBrowserModel.COL_NAME)
        self.assertFalse(
            self.browser._model.setData(idx, "renamed", QtCore.Qt.EditRole)
        )


class ConfigureLaunchedHeader(QtBaseTestCase):
    """Header resolution + the chrome write, against real ``Header`` widgets.

    Policy (which mode a window gets, and when a choice may overwrite a
    panel's own chrome) lives in ``test_ui_handler``; these cover the two
    mechanical halves the handler leans on.
    """

    def test_no_header_resolves_to_none(self):
        from uitk.handlers.ui_handler import UiHandler

        ui = QtWidgets.QWidget()  # no `header` attr, no `findChild` match
        self.assertIsNone(UiHandler._ui_header(ui))

    def test_header_without_config_buttons_resolves_to_none(self):
        from uitk.handlers.ui_handler import UiHandler

        ui = QtWidgets.QWidget()
        ui.header = QtWidgets.QLabel(parent=ui)  # not a uitk Header
        self.assertIsNone(UiHandler._ui_header(ui))

    def test_writes_the_requested_button_set(self):
        from uitk.handlers.ui_handler import UiHandler
        from uitk.widgets.header import Header

        ui = QtWidgets.QWidget()
        ui.header = Header(parent=ui, config_buttons=[])  # empty
        UiHandler._write_header_buttons(ui.header, UiHandler.STICKY_HEADER)
        self.assertEqual(set(ui.header.buttons.keys()), {"menu", "collapse", "hide"})

    def test_falls_back_to_findChild(self):
        from uitk.handlers.ui_handler import UiHandler
        from uitk.widgets.header import Header

        ui = QtWidgets.QWidget()
        # No `.header` attribute, but findChild("header") will match
        h = Header(parent=ui, config_buttons=[])
        h.setObjectName("header")
        self.assertIs(UiHandler._ui_header(ui), h)
        UiHandler._write_header_buttons(
            UiHandler._ui_header(ui), UiHandler.STICKY_HEADER
        )
        self.assertEqual(set(h.buttons.keys()), {"menu", "collapse", "hide"})


class CloseButton(BrowserBase):
    def test_close_hides_visible_ui(self):
        # Launch alpha so it becomes visible
        idx = self.browser._proxy.index(0, 0)
        self.browser._view.setCurrentIndex(idx)
        self.browser._on_action_clicked()
        QtWidgets.QApplication.processEvents()
        ui = self.sb.loaded_ui.alpha
        self.assertTrue(ui.isVisible())
        # Close via the public API
        self.browser._close_ui("alpha")
        QtWidgets.QApplication.processEvents()
        self.assertFalse(ui.isVisible())

    def test_close_no_op_for_unloaded_ui(self):
        # Should not raise
        self.browser._close_ui("never_loaded_name")


class TagsRenderingHtml(BrowserBase):
    def test_inherited_tags_rendered_italic(self):
        # Register a directory with a source-tag that becomes inherited
        # alpha's existing tags are file-only ("foo"); we add a source tag.
        self.sb.register(ui_location=self.dir, tags={"src_tag"})
        QtWidgets.QApplication.processEvents()
        # Render the tags HTML for alpha
        idx = self.browser._proxy.index(
            self.proxy_names().index("alpha"), SwitchboardBrowserModel.COL_TAGS
        )
        html = self.browser._row_delegate._tags_html(idx)
        # Inherited tag uses italic style
        self.assertIn("font-style:italic", html)
        self.assertIn("#src_tag", html)
        # File tag does not have italic in its span
        # (the inherited italic span is closed before the file-tag span)
        file_span_start = html.find("#foo")
        file_span_open = html.rfind("<span", 0, file_span_start)
        self.assertNotIn("font-style:italic", html[file_span_open:file_span_start])


class HeaderMenuAndPresets(BrowserBase):
    def test_header_has_menu_button(self):
        # The browser configures its EditorPanel header with menu+hide
        self.assertIn("menu", self.browser._header.buttons)
        self.assertIn("hide", self.browser._header.buttons)

    def test_browser_is_not_always_on_top(self):
        # Regression guard. The browser is a *launcher*, not a config
        # surface that needs to sit above the windows it edits — so it
        # must not force itself above every other window. Matches
        # mayatk.reference_manager's behavior: parented to the host,
        # but not on-top.
        #
        # SwitchboardBrowser passes ``on_top=False`` explicitly at
        # construction; this test pins that decision.
        self.assertFalse(hasattr(self.browser, "_chk_always_on_top"))
        self.assertFalse(hasattr(self.browser, "_apply_always_on_top"))
        self.assertFalse(hasattr(self.browser, "_on_always_on_top_toggled"))
        flags = self.browser.windowFlags()
        self.assertFalse(
            bool(flags & QtCore.Qt.WindowStaysOnTopHint),
            "Browser must not set WindowStaysOnTopHint — it's a launcher, "
            "not an on-top utility. See SwitchboardBrowser.__init__'s "
            "on_top=False rationale.",
        )

    def test_refresh_button_is_in_header(self):
        # Refresh moved from a menu entry to a top-level header button —
        # one click instead of opening the menu first. Matches mayatk
        # reference_manager's pattern.
        self.assertIn("refresh", self.browser._header.buttons)
        # The old menu button is gone.
        self.assertFalse(hasattr(self.browser, "_btn_refresh"))

    def test_export_preset_data_round_trip(self):
        # Mutate state, export, reset, import — should round-trip.
        self.browser._search.setText("alph, !xyz")
        self.browser.set_search_scope(SCOPE_TAGS)
        self.browser._show.setCurrentText(SHOW_ALL)
        self.browser._toggle_hide_ui("alpha", hide=True)
        self.browser._toggle_hide_tag("rig", hide=True)
        self.browser._cb_on_top.setChecked(True)
        self.browser._cb_frameless.setChecked(False)

        snapshot = self.browser._export_preset_data()

        # Now reset to a different state
        self.browser._search.setText("")
        self.browser.set_search_scope(SCOPE_NAME)
        self.browser._show.setCurrentText(SHOW_VISIBLE)
        self.browser.hidden_uis = set()
        self.browser.hidden_tags = set()
        self.browser._cb_on_top.setChecked(False)
        self.browser._cb_frameless.setChecked(True)

        # Re-import the snapshot
        self.browser._import_preset_data(snapshot)

        self.assertEqual(self.browser._search.text(), "alph, !xyz")
        self.assertEqual(self.browser._search_filter.scope, SCOPE_TAGS)
        self.assertEqual(self.browser._show.currentText(), SHOW_ALL)
        self.assertIn("alpha", self.browser.hidden_uis)
        self.assertIn("rig", self.browser.hidden_tags)
        self.assertTrue(self.browser._cb_on_top.isChecked())
        self.assertFalse(self.browser._cb_frameless.isChecked())

    def test_pin_on_tap_round_trips_through_the_handler(self):
        """A handler-owned preference takes a different route than the launch
        checkboxes beside it: the export reads the HANDLER, and the import's
        ``setChecked`` reaches it only through the toggled handler. Off by
        default, so the round trip has to carry a flip to prove anything.
        Added: 2026-08-27
        """
        handler = self.browser._ui_handler()
        self.assertIsNotNone(handler, "the browser needs a UI handler to own it")
        original = handler.pin_on_tap
        try:
            self.browser._cb_pin_on_tap.setChecked(True)
            self.assertTrue(handler.pin_on_tap)
            snapshot = self.browser._export_preset_data()
            self.assertTrue(snapshot["launch"]["pin_on_tap"])

            self.browser._cb_pin_on_tap.setChecked(False)
            self.assertFalse(handler.pin_on_tap)

            self.browser._import_preset_data(snapshot)
            self.assertTrue(self.browser._cb_pin_on_tap.isChecked())
            self.assertTrue(handler.pin_on_tap, "the import must reach the handler")
        finally:
            handler.pin_on_tap = original

    def test_import_preset_data_tolerates_missing_keys(self):
        # Sparse preset (only the search.text field) should not raise.
        self.browser._import_preset_data({"search": {"text": "expo"}})
        self.assertEqual(self.browser._search.text(), "expo")

    def test_import_preset_data_tolerates_legacy_exclude_section(self):
        # A pre-consolidation preset carried a separate "exclude" section; the
        # single-field browser must ignore it without raising and still apply
        # the search section.
        self.browser._import_preset_data(
            {
                "search": {"text": "keep", "filter_enabled": True},
                "exclude": {"text": "drop", "scope": SCOPE_NAME},
            }
        )
        self.assertEqual(self.browser._search.text(), "keep")
        self.assertFalse(hasattr(self.browser, "_exclude"))

    def test_preset_manager_metadata_provider_wired(self):
        # The PresetManager on the header menu must have our hooks set.
        # Bound-method identity is unstable (each ``self.method`` access
        # creates a new wrapper), so compare equality which checks the
        # underlying function + instance.
        mgr = self.browser._header.menu.presets
        self.assertEqual(mgr.metadata_provider, self.browser._export_preset_data)
        self.assertEqual(mgr.on_metadata_loaded, self.browser._import_preset_data)

    def test_state_reset_preserves_checkbox_label(self):
        # Regression: the state shim used to call ValueManager.set_value,
        # which checks setText *before* setChecked — so a QCheckBox got
        # its visible label clobbered with "True"/"False" on Restore Defaults
        # instead of having its checked state toggled. The shim now
        # dispatches by widget type to call the semantic setter.
        cb = self.browser._cb_frameless
        original_label = cb.text()
        cb.setChecked(False)  # default is True
        self.browser.state.reset(cb)
        self.assertEqual(cb.text(), original_label)
        self.assertTrue(cb.isChecked())  # default restored

    def test_state_reset_resets_combobox_value(self):
        combo = self.browser._show
        combo.setCurrentText(SHOW_ALL)
        self.browser.state.reset(combo)
        # The captured default for show_mode is SHOW_VISIBLE.
        self.assertEqual(combo.currentText(), SHOW_VISIBLE)


class ColumnLayout(BrowserBase):
    def test_action_columns_match_button_width(self):
        view = self.browser._view
        self.assertEqual(view.columnWidth(SwitchboardBrowserModel.COL_ACTION), 22)
        self.assertEqual(view.columnWidth(SwitchboardBrowserModel.COL_CLOSE), 22)

    def test_show_combobox_lists_all_modes(self):
        # The show combo lives in the header menu now; verify the items.
        combo = self.browser._show
        items = [combo.itemText(i) for i in range(combo.count())]
        self.assertEqual(set(items), {SHOW_VISIBLE, SHOW_HIDDEN, SHOW_ALL})


class SwitchboardConstruction(QtBaseTestCase):
    """Verify the browser's flexible Switchboard construction.

    The constructor follows the mayatk MayaUiHandler pattern: use the
    provided switchboard, else stand one up from forwarded kwargs.
    """

    def test_uses_provided_switchboard(self):
        with tempfile.TemporaryDirectory() as d:
            write_ui_file(os.path.join(d, "alpha.ui"), "alpha")
            sb = Switchboard(ui_source=d, log_level="WARNING")
            sb.settings.branch("ui_browser").clear()
            browser = SwitchboardBrowser(switchboard=sb)
            try:
                # Browser must keep the same instance, not clone it
                self.assertIs(browser.sb, sb)
                self.assertIn("alpha", browser._model._names)
            finally:
                browser.deleteLater()

    def test_creates_switchboard_when_none_provided(self):
        # Bare construction yields a valid Switchboard with no UIs: its only
        # rows are the bundled editors -- the browser among them.
        browser = SwitchboardBrowser()
        try:
            self.assertIsInstance(browser.sb, Switchboard)
            self.assertEqual(
                sorted(browser._model._names), sorted(browser.sb.editors.names())
            )
            self.assertIn("ui_browser", browser._model._names)
        finally:
            browser.deleteLater()

    def test_forwards_kwargs_to_new_switchboard(self):
        # ``ui_source`` (and any other Switchboard kwarg) flows through
        # to the auto-created instance.
        with tempfile.TemporaryDirectory() as d:
            write_ui_file(os.path.join(d, "beta.ui"), "beta")
            browser = SwitchboardBrowser(ui_source=d, log_level="WARNING")
            try:
                browser.sb.settings.branch("ui_browser").clear()
                self.assertIn("beta", browser._model._names)
            finally:
                browser.deleteLater()

    def test_rejects_both_switchboard_and_kwargs(self):
        # Mixing an existing instance with construction kwargs is
        # ambiguous — must raise rather than silently drop the kwargs.
        sb = Switchboard(log_level="WARNING")
        try:
            with self.assertRaises(ValueError):
                SwitchboardBrowser(switchboard=sb, ui_source="/tmp/whatever")
        finally:
            # No browser was created, just clean up the switchboard
            pass


class DirectBrowserIsTheRegistryBrowser(QtBaseTestCase):
    """A browser built directly (``SwitchboardBrowser(switchboard=sb)``, the
    documented form) is its switchboard's ``browser`` editor when it has none:
    the launcher's own row and ``sb.editors`` reach THIS window.

    Regression: the row resolved through ``sb.editors``, which knew only the
    browsers it built. With a directly built browser on screen the row read
    hidden, its Launch opened a SECOND browser, Focus did nothing, and
    ``sb.editors.show("ui_browser")`` returned another window.
    """

    def setUp(self):
        super().setUp()
        self.sb = Switchboard(log_level="WARNING")
        self.sb.settings.branch("ui_browser").clear()
        self.browser = SwitchboardBrowser(switchboard=self.sb)
        self.browser.show()
        QtWidgets.QApplication.processEvents()

    def tearDown(self):
        for widget in self._browsers():
            widget.hide()
            widget.deleteLater()
        self.sb.deleteLater()
        for _ in range(3):
            QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 50)
        super().tearDown()

    def _browsers(self, visible=False):
        return [
            w
            for w in QtWidgets.QApplication.topLevelWidgets()
            if isinstance(w, SwitchboardBrowser)
            and w.sb is self.sb
            and (w.isVisible() or not visible)
        ]

    def test_the_row_and_the_registry_reach_the_direct_browser(self):
        handler = self.sb.handlers.editor
        self.assertTrue(handler.is_visible("ui_browser"), "the row reads it hidden")
        self.assertIs(handler.launch("ui_browser"), self.browser)
        QtWidgets.QApplication.processEvents()
        self.assertEqual(self._browsers(visible=True), [self.browser])
        self.assertIs(self.sb.editors.show("ui_browser"), self.browser)

    def test_the_rows_visibility_follows_the_direct_browser(self):
        """The registry's post-build hooks ran on it: the editor handler's
        visibility relay reports its hide."""
        seen = []
        self.sb.on_handler_entry_changed.connect(
            lambda handler, name: seen.append((handler, name))
        )
        self.browser.hide()
        QtWidgets.QApplication.processEvents()
        self.assertIn(("editor", "ui_browser"), seen)
        self.assertFalse(self.sb.handlers.editor.is_visible("ui_browser"))

    def test_a_second_direct_browser_leaves_the_first_in_place(self):
        second = SwitchboardBrowser(switchboard=self.sb)
        self.assertIs(self.sb.editors.peek("ui_browser"), self.browser)
        self.assertIsNot(second, self.browser)


class TableHeaderAlignment(BrowserBase):
    def test_horizontal_header_titles_left_aligned(self):
        # Both titled columns should report left-aligned text via the
        # TextAlignmentRole on the model's headerData.
        for col in (
            SwitchboardBrowserModel.COL_NAME,
            SwitchboardBrowserModel.COL_TAGS,
        ):
            alignment = self.browser._model.headerData(
                col, QtCore.Qt.Horizontal, QtCore.Qt.TextAlignmentRole
            )
            self.assertIsNotNone(alignment, f"col {col} returned no alignment")
            self.assertTrue(int(alignment) & int(QtCore.Qt.AlignLeft))


class HeaderButtons(BrowserBase):
    def test_default_header_buttons_present(self):
        for name in ("menu", "minimize", "hide"):
            self.assertIn(name, self.browser._header.buttons, name)


class CloseButtonRoutesThroughHeader(BrowserBase):
    def test_close_uses_header_hide_window_when_available(self):
        # Launch alpha so it becomes loaded, then attach a uitk Header so
        # we can verify _close_ui routes through Header.hide_window.
        # The test fixtures produce headerless QMainWindows; configuring
        # one explicitly gives us a faithful production-like target.
        from uitk.widgets.header import Header

        idx = self.browser._proxy.index(0, 0)
        self.browser._view.setCurrentIndex(idx)
        self.browser._on_action_clicked()
        QtWidgets.QApplication.processEvents()
        ui = self.sb.loaded_ui.alpha

        # Inject a header. The handler's chrome pass normally does this for
        # us, but our test fixtures have no header in the .ui XML.
        ui.header = Header(parent=ui, config_buttons=["hide"])

        called = {"count": 0}
        original = ui.header.hide_window

        def spy():
            called["count"] += 1
            return original()

        ui.header.hide_window = spy
        try:
            self.browser._close_ui("alpha")
            QtWidgets.QApplication.processEvents()
            self.assertEqual(called["count"], 1)
            self.assertFalse(ui.isVisible())
        finally:
            ui.header.hide_window = original

    def test_close_falls_back_to_hide_for_headerless_ui(self):
        # gamma has no XML <Header> child, just a plain QMainWindow
        ui = self.sb.loaded_ui.gamma
        ui.show()
        QtWidgets.QApplication.processEvents()
        self.assertTrue(ui.isVisible())
        self.browser._close_ui("gamma")
        QtWidgets.QApplication.processEvents()
        self.assertFalse(ui.isVisible())


class FooterStatus(BrowserBase):
    def test_footer_shows_counts_when_no_selection(self):
        self.browser._view.clearSelection()
        self.browser._view.setCurrentIndex(QtCore.QModelIndex())
        self.browser._update_footer_status()
        text = self.browser.footer.statusText()
        self.assertIn("registered", text)
        self.assertIn("visible", text)
        self.assertIn("showing", text)

    def test_footer_shows_selected_ui_name_and_path(self):
        idx = self.browser._proxy.index(0, 0)  # alpha
        self.browser._view.setCurrentIndex(idx)
        self.browser._update_footer_status()
        text = self.browser.footer.statusText()
        self.assertIn("alpha", text)
        # Path of the selected UI is dimmed but present
        path = self.sb.registry.ui_registry.get(
            filename="alpha", return_field="filepath"
        )
        # Path may be HTML-escaped; check just the basename
        self.assertIn(os.path.basename(path), text)

    def test_footer_visibility_indicator_appears_on_visible_ui(self):
        # Launch alpha and verify the footer marks it visible
        idx = self.browser._proxy.index(0, 0)
        self.browser._view.setCurrentIndex(idx)
        self.browser._on_action_clicked()
        QtWidgets.QApplication.processEvents()
        self.browser._update_footer_status()
        text = self.browser.footer.statusText()
        self.assertIn("visible", text)
        # Cleanup
        self.sb.loaded_ui.alpha.hide()

    def test_footer_updates_on_selection_change(self):
        # Selecting different rows should change the footer text
        idx_alpha = self.browser._proxy.index(0, 0)
        idx_beta = self.browser._proxy.index(1, 0)
        self.browser._view.setCurrentIndex(idx_alpha)
        text_alpha = self.browser.footer.statusText()
        self.browser._view.setCurrentIndex(idx_beta)
        text_beta = self.browser.footer.statusText()
        self.assertNotEqual(text_alpha, text_beta)
        self.assertIn("alpha", text_alpha)
        self.assertIn("beta", text_beta)


class RowFollowsVisibilityFromAnyShowPath(BrowserBase):
    """The row's action icon must track ``ui.isVisible()`` regardless of
    *which* code path showed or hid the UI.

    Regression context: the icon used to flip to "Focus" only when the UI
    was launched via the browser's own action button (because that's
    where ``_wire_visibility`` ran). UIs shown by other paths — marking
    menu, ``sb.loaded_ui.<name>.show()``, slot code calling
    ``UiHandler.show()`` — never had on_show/on_hide piped through, so
    the row stayed stuck on its initial icon. Especially visible after
    closing the UI via its own header X: the model never heard about
    the hide, action button kept showing "Focus".

    The fix wires visibility centrally on ``Switchboard.on_ui_loaded``
    so every loaded UI — regardless of launch path — drives row state.
    """

    def _action_tooltip(self, name: str) -> str:
        row = next(
            i
            for i in range(self.browser._model.rowCount())
            if self.browser._model.index(i, 0).data(SwitchboardBrowserModel.NameRole)
            == name
        )
        src = self.browser._model.index(row, SwitchboardBrowserModel.COL_ACTION)
        proxy = self.browser._proxy.mapFromSource(src)
        container = self.browser._view.indexWidget(proxy)
        btn = container.findChild(QtWidgets.QPushButton) if container else None
        return btn.toolTip() if btn else ""

    def test_show_outside_browser_flips_row_to_focus(self):
        # Load + show via direct loaded_ui access (mimics what a marking
        # menu does — UiHandler.launch is never called).
        ui = self.sb.loaded_ui.alpha
        ui.show()
        for _ in range(5):
            QtWidgets.QApplication.processEvents()
        self.assertEqual(self._action_tooltip("alpha"), "Focus alpha")

    def test_hide_outside_browser_flips_row_back_to_launch(self):
        # The user's exact symptom: after the UI is hidden by a non-browser
        # path, the row must revert to "Launch ...".
        ui = self.sb.loaded_ui.alpha
        ui.show()
        for _ in range(5):
            QtWidgets.QApplication.processEvents()
        ui.hide()
        for _ in range(5):
            QtWidgets.QApplication.processEvents()
        self.assertEqual(self._action_tooltip("alpha"), "Launch alpha")


class TagCellRenderingAndPerf(BrowserBase):
    """Pin three independent fixes that together polish the table UX:

    1. Tag chips don't wrap — long content clips horizontally so the
       fixed 22px row height doesn't crop a half-rendered second line.
    2. Selection style: 1px white border, transparent background — no
       dark-theme blue overlay washing out the chip colors.
    3. While the browser is hidden, per-event ``_do_full_refresh``
       calls are skipped. Previously these fired on every UI show/hide
       in the host app, building new row buttons no one could see —
       the source of the post-browser sluggishness in tentacle.
    """

    def test_tag_doc_has_nowrap(self):
        from qtpy import QtGui

        wrap = self.browser._row_delegate._doc.defaultTextOption().wrapMode()
        self.assertEqual(wrap, QtGui.QTextOption.NoWrap)

    def test_view_inline_stylesheet_is_minimal(self):
        """Selection / hover styling lives in the global QSS now; the
        only per-view override is zero item padding so the 22px action
        cells fit their icon buttons tightly. The pre-2026 inline
        override (hardcoded background + selection colors) hid custom
        cell color coding — guard against its return."""
        ss = self.browser._view.styleSheet()
        self.assertIn("padding: 0", ss)
        self.assertNotIn(
            "background", ss, "Background should come from the theme, not inline QSS."
        )
        self.assertNotIn(
            "selected",
            ss,
            "Selection styling should come from the global QSS "
            "(QAbstractItemView::item:selected), not inline.",
        )

    def test_delegate_does_not_strip_selection_state(self):
        """The browser delegate must let the global QSS ``:selected``
        styling paint through.  Stripping ``State_Selected`` (the
        ``RowSelectionBorderDelegate`` opt-in pattern, for editors with
        color-coded cells like ``ColorMappingEditor``) would hide the
        standard blue selection fill the user expects on the browser.
        Locked in to catch a future re-inheritance.
        """
        from uitk.widgets.delegates.row_selection import RowSelectionBorderDelegate

        self.assertNotIsInstance(
            self.browser._row_delegate,
            RowSelectionBorderDelegate,
            "Browser delegate must NOT inherit RowSelectionBorderDelegate "
            "— the browser uses the standard blue-fill selection from QSS, "
            "not the transparent-with-border opt-in for color-cell editors.",
        )

    def test_view_has_mouse_tracking_for_hover_qss(self):
        """``QStyle::State_MouseOver`` (and therefore QSS ``:hover``)
        only fires on cursor moves when the view has mouse tracking
        enabled.  Without it the hover tint silently never renders —
        a regression that's invisible until you actually look at the
        browser, so lock it in here.
        """
        self.assertTrue(
            self.browser._view.hasMouseTracking(),
            "Browser view must have mouseTracking enabled for QSS "
            "item :hover styling to fire on cursor moves.",
        )

    def test_hidden_browser_skips_full_refresh(self):
        # Track refresh calls.
        calls = []
        orig = self.browser._do_full_refresh
        self.browser._do_full_refresh = lambda: calls.append(1) or orig()
        # Visible: signal -> deferred -> one refresh.
        self.browser.show()
        QtWidgets.QApplication.processEvents()
        calls.clear()
        self.sb.handlers.ui._notify_entries_changed("alpha")
        for _ in range(5):
            QtWidgets.QApplication.processEvents()
        self.assertGreaterEqual(len(calls), 1)
        # Hidden: signals batched into the dirty flag, zero refreshes.
        self.browser.hide()
        QtWidgets.QApplication.processEvents()
        calls.clear()
        for _ in range(3):
            self.sb.handlers.ui._notify_entries_changed("alpha")
        for _ in range(5):
            QtWidgets.QApplication.processEvents()
        self.assertEqual(
            len(calls),
            0,
            "While hidden, the browser must not run full-refresh work.",
        )
        self.assertTrue(self.browser._dirty_while_hidden)
        # Re-show: exactly one consolidated refresh.
        self.browser.show()
        QtWidgets.QApplication.processEvents()
        self.assertGreaterEqual(len(calls), 1)
        self.assertFalse(self.browser._dirty_while_hidden)


class HideInheritedTagsToggle(BrowserBase):
    """The "Hide inherited tags" menu option drops registration-time
    tags (filename suffix, source-dir tag, entry-point extras) from
    both the row chips and the top tag-filter chip strip. Off by
    default; setting persists.
    """

    def _alpha_tags_html(self) -> str:
        row = next(
            i
            for i in range(self.browser._model.rowCount())
            if self.browser._model.index(i, 0).data(SwitchboardBrowserModel.NameRole)
            == "alpha"
        )
        idx = self.browser._model.index(row, SwitchboardBrowserModel.COL_TAGS)
        return self.browser._row_delegate._tags_html(idx)

    def test_toggle_exists_and_off_by_default(self):
        self.assertTrue(hasattr(self.browser, "_cb_hide_inherited_tags"))
        self.assertFalse(self.browser._cb_hide_inherited_tags.isChecked())

    def test_toggle_drops_inherited_tags_from_row_chips(self):
        # alpha has file tags {"anim","rig"} from setUp. Mark them as
        # *inherited* by setting source-directory tags.
        self.sb.register(ui_location=self.dir, tags={"src_inherited"})
        QtWidgets.QApplication.processEvents()
        # Off: inherited visible.
        html = self._alpha_tags_html()
        self.assertIn("src_inherited", html)
        # On: inherited dropped.
        self.browser._cb_hide_inherited_tags.setChecked(True)
        QtWidgets.QApplication.processEvents()
        html = self._alpha_tags_html()
        self.assertNotIn("src_inherited", html)


class TagEditorEscape(BrowserBase):
    """Esc must always dismiss the tag inline editor.

    Default Qt behavior: QLineEdit consumes Esc when it has an undoable
    change (typed text) — reverting the text but *not* closing the
    editor. From the user's view that's "I can't exit edit mode
    without making an entry": they type, change their mind, hit Esc,
    text clears but the editor stays open.

    The delegate's eventFilter intercepts Esc and emits
    ``closeEditor(NoHint)`` so the editor goes away regardless of
    QLineEdit's undo state.
    """

    def _open_editor(self):
        # Showing the browser ensures the view has a real geometry, so
        # edit() actually creates the delegate's editor. Without show()
        # the view's layout is empty and QApplication.focusWidget()
        # never sees the editor.
        self.browser.resize(500, 300)
        self.browser.show()
        QtWidgets.QApplication.processEvents()
        row = next(
            i
            for i in range(self.browser._model.rowCount())
            if self.browser._model.index(i, 0).data(SwitchboardBrowserModel.NameRole)
            == "alpha"
        )
        src = self.browser._model.index(row, SwitchboardBrowserModel.COL_TAGS)
        proxy = self.browser._proxy.mapFromSource(src)
        self.browser._view.edit(proxy)
        QtWidgets.QApplication.processEvents()
        # The editor is the QLineEdit child of the view's viewport.
        return self.browser._view.viewport().findChild(QtWidgets.QLineEdit)

    def _send_escape(self, editor):
        from qtpy import QtGui

        ev = QtGui.QKeyEvent(
            QtCore.QEvent.KeyPress, QtCore.Qt.Key_Escape, QtCore.Qt.NoModifier
        )
        QtWidgets.QApplication.sendEvent(editor, ev)
        QtWidgets.QApplication.processEvents()

    def test_escape_closes_editor_when_empty(self):
        editor = self._open_editor()
        self.assertIsInstance(editor, QtWidgets.QLineEdit)
        self._send_escape(editor)
        self.assertEqual(
            self.browser._view.state(),
            QtWidgets.QAbstractItemView.NoState,
        )

    def test_escape_closes_editor_after_typing(self):
        # The user's specific scenario: they type, change their mind,
        # press Esc — editor must close (without committing the typed
        # change). Pre-fix: QLineEdit consumed Esc to revert, leaving
        # editor open.
        editor = self._open_editor()
        editor.setText("partial typing that won't be saved")
        self._send_escape(editor)
        self.assertEqual(
            self.browser._view.state(),
            QtWidgets.QAbstractItemView.NoState,
            "Esc with an undoable change must still close the editor.",
        )


class InlineTagEditingIsTheOnlyPath(BrowserBase):
    """Tag editing is exclusively inline — no modal popup.

    Regression guards:
      * ``TagEditDialog`` class was deleted (no longer imported).
      * Right-click ``Edit tags`` triggers ``QTableView.edit`` on the
        Tags cell, which opens the same inline QLineEdit delegate that
        double-click uses. One UX path, not two.
      * External-tool rows aren't editable (no file-backing) — the
        context-menu item simply isn't offered for those rows.
    """

    def test_tag_edit_dialog_class_removed(self):
        import uitk.widgets.editors.switchboard_browser as mod

        self.assertFalse(
            hasattr(mod, "TagEditDialog"),
            "TagEditDialog must stay deleted — inline edit is the only path.",
        )
        self.assertFalse(
            hasattr(self.browser, "_edit_tags_for"),
            "_edit_tags_for invoked the popup; it should no longer exist.",
        )

    def test_double_click_tags_cell_opens_inline_editor(self):
        # File-backed entries' tag cells must be ItemIsEditable so the
        # view's DoubleClicked trigger spawns the delegate's QLineEdit.
        src_idx = self.browser._model.index(0, SwitchboardBrowserModel.COL_TAGS)
        self.assertTrue(
            bool(self.browser._model.flags(src_idx) & QtCore.Qt.ItemIsEditable),
            "File-backed entries' tag cells must be ItemIsEditable.",
        )
        # Programmatically call edit() and verify the view entered editing
        # state. (PySide's edit() slot returns None — we check state instead.)
        proxy_idx = self.browser._proxy.mapFromSource(src_idx)
        self.browser._view.edit(proxy_idx)
        QtWidgets.QApplication.processEvents()
        self.assertEqual(
            self.browser._view.state(),
            QtWidgets.QAbstractItemView.EditingState,
            "View should be in EditingState after edit() on the Tags cell.",
        )

    def test_view_edit_triggers_include_double_click(self):
        # The view's edit-triggers must include DoubleClicked so the user
        # gesture actually fires the inline editor (vs. requiring F2).
        # PySide6 returns flag enums that don't coerce to int; use the
        # flag bitwise-AND operation directly.
        triggers = self.browser._view.editTriggers()
        self.assertTrue(
            bool(triggers & QtWidgets.QAbstractItemView.DoubleClicked),
            "DoubleClicked must be in editTriggers — the canonical "
            "tag-editing gesture is double-click on the Tags cell.",
        )


class EntryFilterStructural(QtBaseTestCase):
    """Structural inc/exc entry filter (``SwitchboardBrowser(inc=..., exc=...)``).

    Unlike the user-curated hide lists (which filter *rows* and can be
    toggled from the Show combo), the entry filter is an embed-time policy:
    excluded entries are never materialized into the model at all — absent
    from counts, chips, presets, and (critically) from the entry-changed
    signal path. Host apps use it to keep non-standalone UIs out of the
    launcher (e.g. tentacle hides the marking menu's ``*#startmenu*`` /
    ``*#submenu*`` gesture pages). Patterns are ``pythontk.filter_list``
    shell-style wildcards.
    """

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        write_ui_file(os.path.join(d, "alpha.ui"), "alpha", "anim")
        write_ui_file(os.path.join(d, "delta.ui"), "delta", "")
        write_ui_file(os.path.join(d, "cameras#startmenu.ui"), "cameras_startmenu")
        write_ui_file(os.path.join(d, "uv#submenu.ui"), "uv_submenu")
        # Editor rows opted out: the filter cases count registered UIs.
        self.sb = Switchboard(
            ui_source=d, log_level="WARNING", handlers={"editor": None}
        )
        self.sb.settings.branch("ui_browser").clear()
        self.browser = None

    def tearDown(self):
        try:
            self.sb.on_ui_tags_changed.disconnect()
        except (RuntimeError, TypeError):
            pass
        if self.browser is not None:
            self.browser.setParent(None)
            self.browser.deleteLater()
        self.sb.deleteLater()
        for _ in range(3):
            QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 50)
        self.tmp.cleanup()
        super().tearDown()

    def _make_browser(self, **kwargs):
        self.browser = SwitchboardBrowser(self.sb, **kwargs)
        self.browser.resize(500, 300)
        self.browser.show()
        QtWidgets.QApplication.processEvents()
        return self.browser

    MARKING_MENU_EXC = ["*#startmenu*", "*#submenu*"]

    def test_exc_removes_entries_structurally(self):
        browser = self._make_browser(exc=self.MARKING_MENU_EXC)
        self.assertEqual(sorted(browser._model._names), ["alpha", "delta"])

    def test_exc_removes_inherited_tags_from_chip_pool(self):
        """An excluded entry contributes nothing — not even its tags."""
        browser = self._make_browser(exc=self.MARKING_MENU_EXC)
        tags = set(browser._model.all_unique_tags())
        self.assertNotIn("startmenu", tags)
        self.assertNotIn("submenu", tags)

    def test_inc_limits_to_matching(self):
        browser = self._make_browser(inc="alpha*")
        self.assertEqual(browser._model._names, ["alpha"])

    def test_entry_changed_for_excluded_name_is_ignored(self):
        """Gesture traffic must not churn the model.

        Marking-menu pages emit ``on_handler_entry_changed`` on every
        show/hide during a gesture (visibility wiring). For a name the
        entry filter excludes, the model must short-circuit — no reset,
        no dataChanged — or an open browser makes the marking menu
        sluggish (an unknown name used to trigger a full coarse
        ``_refresh`` per signal).
        """
        browser = self._make_browser(exc=self.MARKING_MENU_EXC)
        resets, changes = [], []
        browser._model.modelReset.connect(lambda: resets.append(1))
        browser._model.dataChanged.connect(lambda *_a: changes.append(1))

        self.sb.on_handler_entry_changed.emit("ui", "cameras#startmenu")
        QtWidgets.QApplication.processEvents()

        self.assertEqual(resets, [])
        self.assertEqual(changes, [])

    def test_set_entry_filter_runtime(self):
        browser = self._make_browser()
        self.assertEqual(browser._model.rowCount(), 4)

        browser.set_entry_filter(exc=self.MARKING_MENU_EXC)
        self.assertEqual(sorted(browser._model._names), ["alpha", "delta"])

        browser.set_entry_filter()  # clear
        self.assertEqual(browser._model.rowCount(), 4)

    def test_filter_kwargs_compose_with_existing_switchboard(self):
        """inc/exc are browser-level options — they must not trip the
        'switchboard OR switchboard_kwargs' constructor guard."""
        browser = self._make_browser(exc=self.MARKING_MENU_EXC)
        self.assertIs(browser.sb, self.sb)

    def test_index_widgets_rebuilt_after_model_reset(self):
        """A coarse model reset must not leave rows without their buttons.

        Regression: ``SwitchboardBrowserModel._refresh`` emits a model reset
        (begin/endResetModel) on any coarse registry change while the browser
        is open. A reset drops every row's ``setIndexWidget`` Launch/Close
        button, but the browser only wired ``_defer_full_refresh`` to
        dataChanged / rowsInserted / rowsRemoved / layoutChanged — never
        ``modelReset`` — so the buttons vanished and never rebuilt. The
        ``_model.modelReset`` connection restores them.
        """
        browser = self._make_browser()
        proxy = browser._proxy
        self.assertGreater(proxy.rowCount(), 0, "need at least one visible row")
        # Close is offered only on an open window's row: open the first one.
        ui = getattr(self.sb.loaded_ui, proxy.index(0, 0).data())
        ui.show()
        self.addCleanup(ui.hide)
        for _ in range(5):  # the row rebuild is deferred
            QtWidgets.QApplication.processEvents()

        # Baseline: the first visible row carries action + close buttons.
        action_idx = proxy.index(0, SwitchboardBrowserModel.COL_ACTION)
        self.assertIsNotNone(browser._view.indexWidget(action_idx))
        close_idx = proxy.index(0, SwitchboardBrowserModel.COL_CLOSE)
        self.assertIsNotNone(browser._view.indexWidget(close_idx))

        # Coarse registry change → beginResetModel/endResetModel. This is
        # what an entries-changed signal drives (handler add/remove).
        browser._model._refresh()
        QtWidgets.QApplication.processEvents()  # let the deferred refresh run

        action_idx = proxy.index(0, SwitchboardBrowserModel.COL_ACTION)
        close_idx = proxy.index(0, SwitchboardBrowserModel.COL_CLOSE)
        self.assertIsNotNone(
            browser._view.indexWidget(action_idx),
            "action/launch button missing after a model reset",
        )
        self.assertIsNotNone(
            browser._view.indexWidget(close_idx),
            "close button missing after a model reset",
        )


class RowButtons(BrowserBase):
    """Close sits left of Launch and shows only on an open window's row;
    Launch keeps its icon and, while the window is open, tints it the theme's
    checked color over an unchanged ground. A refresh updates the buttons in
    place, so a press is never cut off by a rebuild."""

    M = SwitchboardBrowserModel

    def _button(self, name, column):
        model = self.browser._model
        row = model._names.index(name)
        proxy = self.browser._proxy.mapFromSource(model.index(row, column))
        container = self.browser._view.indexWidget(proxy)
        return container.findChild(QtWidgets.QPushButton) if container else None

    def _settle(self):
        for _ in range(5):
            QtWidgets.QApplication.processEvents()

    def _open(self, name):
        ui = getattr(self.sb.loaded_ui, name)
        ui.show()
        self.addCleanup(ui.hide)
        self._settle()
        return ui

    def test_close_sits_left_of_launch(self):
        self.assertEqual(self.M.COL_CLOSE + 1, self.M.COL_ACTION)

    def test_an_open_window_tints_its_launch_icon_and_keeps_the_ground(self):
        from uitk.managers.icon_manager import IconManager

        launch = self._button("alpha", self.M.COL_ACTION)
        self.assertFalse(launch.isCheckable(), "state is the glyph, not a check")
        info = IconManager.registered_info(launch)
        self.assertEqual((info["name"], info["color"]), ("open_external", None))

        self._open("alpha")
        launch = self._button("alpha", self.M.COL_ACTION)
        info = IconManager.registered_info(launch)
        self.assertEqual(info["name"], "open_external")
        checked = IconManager._normalize_color(
            self.browser.style.resolve_variable("BUTTON_CHECKED", launch)
        )
        self.assertEqual(info["color"], checked, "the theme's checked color")
        self.assertFalse(launch.isChecked())

        focused = []
        self.browser._focus = focused.append
        launch.click()
        self.assertEqual(focused, ["alpha"], "an open window's click focuses it")

    def test_a_theme_change_retints_an_open_windows_launch(self):
        """A tinted icon is pinned, so the theme's icon sweep passes it by;
        the browser re-tints it on its own style change."""
        from uitk.managers.icon_manager import IconManager
        from uitk.themes.style_sheet import StyleSheet

        self._open("alpha")
        for theme in ("dark", "high-contrast"):
            StyleSheet().set(self.browser, theme=theme)
            self._settle()
            launch = self._button("alpha", self.M.COL_ACTION)
            self.assertEqual(
                IconManager.registered_info(launch)["color"],
                IconManager._normalize_color(
                    StyleSheet.themes[theme]["BUTTON_CHECKED"]
                ),
                theme,
            )

    def test_a_new_launch_button_has_its_icon_without_a_checked_color(self):
        """A theme without BUTTON_CHECKED leaves an open row's Launch untinted,
        not blank."""
        from uitk.managers.icon_manager import IconManager

        self._open("alpha")
        model = self.browser._model
        proxy = self.browser._proxy.mapFromSource(
            model.index(model._names.index("alpha"), self.M.COL_ACTION)
        )
        self.browser._view.setIndexWidget(proxy, None)  # a row that needs a new one
        with patch.object(self.browser.style, "resolve_variable", return_value=None):
            self.browser._refresh_row_widgets()
        info = IconManager.registered_info(self._button("alpha", self.M.COL_ACTION))
        self.assertEqual((info or {}).get("name"), "open_external")

    def test_close_is_offered_only_on_an_open_windows_row(self):
        col = self.M.COL_CLOSE
        self.assertFalse(self._button("alpha", col).isVisibleTo(self.browser))

        ui = self._open("alpha")
        close = self._button("alpha", col)
        self.assertTrue(close.isVisibleTo(self.browser))
        close.click()
        self._settle()
        self.assertFalse(ui.isVisible())
        self.assertFalse(self._button("alpha", col).isVisibleTo(self.browser))

    def test_a_refresh_updates_the_buttons_in_place(self):
        """Another window opening or closing never replaces a row's buttons
        (a press on one that a rebuild deleted would never click)."""
        before = {
            (n, c): self._button(n, c)
            for n in ("alpha", "beta")
            for c in (self.M.COL_ACTION, self.M.COL_CLOSE)
        }
        ui = self._open("beta")
        ui.hide()
        self._settle()
        self.browser._do_full_refresh()
        for (name, column), button in before.items():
            self.assertIs(self._button(name, column), button, (name, column))


class ChipStrip(BrowserBase):
    """The clickable tag strip auto-hides: it shows while the search row or
    the strip is hovered, or while a tag filter is on, and never when it has
    no tags to offer."""

    def setUp(self):
        super().setUp()
        # The window may have opened under the cursor, wherever an earlier test left it.
        self.browser.move(QtGui.QCursor.pos() + QtCore.QPoint(40, 40))
        for widget in (self._search_row(), self.browser._search, self._strip()):
            self._hover(widget, inside=False)
        self._outlast_the_hide_delay()

    def _strip(self):
        return self.browser._chip_scroll

    def _search_row(self):
        return self.browser._search.parentWidget()  # the option-box container

    def _hover(self, widget, inside=True):
        kind = QtCore.QEvent.Enter if inside else QtCore.QEvent.Leave
        QtWidgets.QApplication.sendEvent(widget, QtCore.QEvent(kind))
        QtWidgets.QApplication.processEvents()

    def _outlast_the_hide_delay(self):
        from qtpy.QtTest import QTest

        QTest.qWait(self.browser.CHIP_HIDE_DELAY_MS + 150)

    def test_the_strip_shows_while_the_search_row_is_hovered(self):
        self.assertFalse(self._strip().isVisible(), "hidden until wanted")
        self._hover(self._search_row())
        self.assertTrue(self._strip().isVisible())
        self._hover(self._search_row(), inside=False)
        self._hover(self._strip())  # moving down onto the chips keeps it
        self._outlast_the_hide_delay()
        self.assertTrue(self._strip().isVisible())
        self._hover(self._strip(), inside=False)
        self._outlast_the_hide_delay()
        self.assertFalse(self._strip().isVisible())

    def test_an_active_tag_filter_keeps_the_strip_shown(self):
        self._hover(self._search_row())
        self.browser._chip_buttons["anim"].setChecked(True)
        self._hover(self._search_row(), inside=False)
        self._outlast_the_hide_delay()
        QtWidgets.QApplication.processEvents()
        self.assertTrue(self._strip().isVisible(), "an active filter stays shown")

    def test_a_strip_with_no_tags_never_shows(self):
        self.browser._search.setText("gamma")  # the one untagged UI
        self.browser._apply_filter()
        for _ in range(5):
            QtWidgets.QApplication.processEvents()
        self.assertEqual(self.browser._chip_buttons, {})
        self._hover(self._search_row())
        self.assertFalse(self._strip().isVisible())


class HeaderColumns(BrowserBase):
    """The header's right-click menu shows and hides columns (ColumnConfig),
    and the Description column reads the entry's description."""

    M = SwitchboardBrowserModel

    def config(self, browser=None):
        from uitk.widgets.column_config import ColumnConfig

        return ColumnConfig.of((browser or self.browser)._view)

    def hidden(self, browser=None):
        header = (browser or self.browser)._view.horizontalHeader()
        return [c for c in range(header.count()) if header.isSectionHidden(c)]

    def test_the_menu_names_every_column_and_name_cannot_be_hidden(self):
        config = self.config()
        self.assertIsNotNone(config, "the header has a column menu")
        self.assertEqual(
            config.labels(), ["Name", "Tags", "Description", "Close", "Launch"]
        )
        self.assertFalse(config.set_hidden(self.M.COL_NAME, True))

    def test_description_starts_hidden_and_a_choice_is_kept(self):
        self.assertEqual(self.hidden(), [self.M.COL_DESC])
        config = self.config()
        config.set_hidden(self.M.COL_DESC, False)
        config.set_hidden(self.M.COL_TAGS, True)
        again = self.track_widget(SwitchboardBrowser(self.sb))
        self.assertEqual(self.hidden(again), [self.M.COL_TAGS])

    def test_a_browser_can_default_other_columns_under_its_own_layout(self):
        """The hub's browser hides Tags and shows Description by default; its
        layout is kept apart, so the main browser's choices never reach it."""
        self.config().set_hidden(self.M.COL_CLOSE, True)  # the main browser's
        hub = self.track_widget(
            SwitchboardBrowser(self.sb, hidden_by_default=["tags"], layout_key="hub")
        )
        self.assertEqual(self.hidden(hub), [self.M.COL_TAGS])

    def test_one_column_can_be_named_alone_and_a_typo_names_the_choices(self):
        hub = self.track_widget(
            SwitchboardBrowser(self.sb, hidden_by_default="Tags", layout_key="one")
        )
        self.assertEqual(self.hidden(hub), [self.M.COL_TAGS])
        with self.assertRaises(ValueError) as caught:
            SwitchboardBrowser(self.sb, hidden_by_default=["tag"], layout_key="typo")
        self.assertIn("'tag'", str(caught.exception))
        self.assertIn("description", str(caught.exception))

    def test_a_column_can_be_its_index_and_none_hides_none(self):
        resolve = SwitchboardBrowser._column_indices
        self.assertEqual(resolve([self.M.COL_TAGS, "Description"]), [1, 2])
        self.assertEqual(resolve(self.M.COL_TAGS), [self.M.COL_TAGS])
        self.assertEqual(resolve(None), [])
        for bad in ([self.M.COLUMN_COUNT], [-1], [True], [1.0], 1.0, object()):
            with self.assertRaises(ValueError, msg=bad):
                resolve(bad)
        # A one-pass iterable is read once: a bad name in it is still named.
        with self.assertRaises(ValueError):
            resolve(c for c in ("tags", "nope"))

    def test_the_description_cell_shows_it_and_its_tooltip_shows_it_all(self):
        model = self.browser._model
        row = model._names.index("alpha")
        cell = model.index(row, self.M.COL_DESC)
        self.assertEqual(cell.data(), ALPHA_DESCRIPTION)
        self.assertEqual(cell.data(QtCore.Qt.ToolTipRole), ALPHA_DESCRIPTION)
        bare = model.index(model._names.index("gamma"), self.M.COL_DESC)
        self.assertIsNone(bare.data(QtCore.Qt.ToolTipRole), "no empty tooltip")

    def test_with_tags_and_description_hidden_the_name_takes_the_width(self):
        self.config().set_hidden(self.M.COL_TAGS, True)
        QtWidgets.QApplication.processEvents()
        view = self.browser._view
        header = view.horizontalHeader()
        self.assertEqual(header.sectionSize(self.M.COL_ACTION), 22)
        self.assertEqual(header.sectionSize(self.M.COL_CLOSE), 22)
        self.assertEqual(
            header.sectionSize(self.M.COL_NAME), view.viewport().width() - 44
        )


class WindowSize(BrowserBase):
    """The browser comes back at the size it was closed at, in a new session
    too (its geometry is persisted, like the other editors' windows)."""

    def _reopen(self, **kwargs):
        again = self.track_widget(SwitchboardBrowser(self.sb, **kwargs))
        again.show()
        QtWidgets.QApplication.processEvents()
        return again

    def test_a_resized_browser_comes_back_at_its_size(self):
        self.browser.resize(611, 433)
        QtWidgets.QApplication.processEvents()
        self.browser.hide()  # the close path saves
        self.assertEqual(self._reopen().size(), QtCore.QSize(611, 433))

    def test_a_first_show_keeps_the_size_it_was_given(self):
        """Nothing saved: no fit to content shrinks it (BrowserBase sized it)."""
        self.assertEqual(self.browser.size(), QtCore.QSize(500, 300))

    def test_a_browser_with_its_own_layout_keeps_its_own_size(self):
        hub = self._reopen(layout_key="hub")
        hub.resize(377, 288)
        QtWidgets.QApplication.processEvents()
        hub.hide()
        self.browser.resize(611, 433)
        QtWidgets.QApplication.processEvents()
        self.browser.hide()
        self.assertEqual(self._reopen(layout_key="hub").size(), QtCore.QSize(377, 288))
        self.assertEqual(self._reopen().size(), QtCore.QSize(611, 433))


class DuplicateNameCollisionRendersOneRow(BrowserBase):
    """Regression: two entries sharing a name (e.g. a .ui and an external app
    both named 'foo') from different handlers must render exactly ONE row —
    the last-write-wins entry that launch/close/focus dispatch to via
    entry_for_name. Previously ``_entries`` kept every duplicate, so a
    shadowed ghost row rendered and its Launch/Close/Focus buttons operated
    on the OTHER handler's entry.
    """

    class _StubHandler:
        def __init__(self, label):
            self.label = label

        def is_visible(self, name):
            return False

        def entries(self):
            return []

    def _dup_entries(self):
        from uitk.handlers.handler_entry import HandlerEntry

        return [
            HandlerEntry(name="dup", kind="ui_file", handler=self._StubHandler("a")),
            HandlerEntry(
                name="dup",
                kind="external_subprocess",
                handler=self._StubHandler("b"),
            ),
        ]

    def test_duplicate_name_renders_single_row(self):
        entries = self._dup_entries()
        model = self.browser._model
        orig = self.sb.iter_handler_entries
        self.sb.iter_handler_entries = lambda: iter(entries)
        try:
            model._refresh()
            self.assertEqual(model.rowCount(), 1)
            self.assertEqual(model._names, ["dup"])
        finally:
            self.sb.iter_handler_entries = orig
            model._refresh()

    def test_rendered_row_is_the_dispatch_target(self):
        entries = self._dup_entries()
        model = self.browser._model
        orig = self.sb.iter_handler_entries
        self.sb.iter_handler_entries = lambda: iter(entries)
        try:
            model._refresh()
            rendered = model._entries[0]
            dispatched = model.entry_for_name("dup")
            # The single rendered row IS the entry launch/close/focus resolve
            # to (the last-registered handler wins) — no misrouting ghost row.
            self.assertIs(rendered, dispatched)
            self.assertIs(dispatched.handler, entries[1].handler)
        finally:
            self.sb.iter_handler_entries = orig
            model._refresh()


class ImportPresetPersistsTheme(BrowserBase):
    """Regression: importing a preset that carries a launch.theme must persist
    ``opt_theme`` to settings. The theme combo is set with signals blocked, so
    its currentTextChanged->opt_theme persistence never fired and the theme
    silently reverted on the next restart (every other launch option survived).
    """

    def test_import_preset_writes_opt_theme(self):
        combo = self.browser._cmb_theme
        current = combo.currentText()
        other = next(
            (
                combo.itemText(i)
                for i in range(combo.count())
                if combo.itemText(i) != current
            ),
            None,
        )
        self.assertIsNotNone(other, "need at least two registered themes")

        self.browser._import_preset_data({"launch": {"theme": other}})

        self.assertEqual(combo.currentText(), other)
        self.assertEqual(self.browser._settings.value("opt_theme"), other)

    def test_import_preset_without_theme_leaves_opt_theme_unset(self):
        # A preset that omits launch.theme must not write opt_theme.
        self.browser._import_preset_data({"search": {"text": "expo"}})
        self.assertIsNone(self.browser._settings.value("opt_theme"))


class ContextMenusFreedOnClose(BrowserBase):
    """Regression: right-click context menus were parented to the browser and
    never freed, accumulating one orphan QMenu (plus its actions/lambda
    connections) per right-click for the browser's lifetime. Each menu must now
    carry WA_DeleteOnClose so it is scheduled for deletion when it closes.
    """

    def _recording_menu_cls(self, sink):
        class _RecordingMenu(QtWidgets.QMenu):
            def exec_(self_inner, *a, **k):  # noqa: N805
                sink.append(self_inner)
                return None

        return _RecordingMenu

    def test_chip_context_menu_sets_delete_on_close(self):
        created = []
        orig = QtWidgets.QMenu
        QtWidgets.QMenu = self._recording_menu_cls(created)
        try:
            btn = QtWidgets.QPushButton()
            self.browser._on_chip_context_menu("rig", btn, QtCore.QPoint(0, 0))
        finally:
            QtWidgets.QMenu = orig
        self.assertEqual(len(created), 1)
        self.assertTrue(created[0].testAttribute(QtCore.Qt.WA_DeleteOnClose))

    def test_row_context_menu_sets_delete_on_close(self):

        view = self.browser._view
        idx = view.model().index(0, 0)
        self.assertTrue(idx.isValid(), "need at least one visible row")

        created = []
        orig_menu = QtWidgets.QMenu
        orig_index_at = view.indexAt
        QtWidgets.QMenu = self._recording_menu_cls(created)
        view.indexAt = lambda pos: idx
        try:
            self.browser._on_row_context_menu(QtCore.QPoint(1, 1))
        finally:
            QtWidgets.QMenu = orig_menu
            view.indexAt = orig_index_at
        self.assertEqual(len(created), 1)
        self.assertTrue(created[0].testAttribute(QtCore.Qt.WA_DeleteOnClose))


class LaunchCodeAction(BrowserBase):
    """The row menu's *Copy launch code*: the entry's handler renders a
    standalone snippet from the browser's own launch options, and the browser
    puts it on the clipboard. Editor rows are on, so the browser is a row."""

    EDITORS = True

    def _menu(self, name, trigger=None):
        """Right-click *name*'s row; return the menu's action texts, having
        triggered the action titled *trigger* (inside ``exec_``, while the
        menu is alive)."""

        view = self.browser._view
        idx = view.model().index(self.proxy_names().index(name), 0)
        texts = []

        class _RecordingMenu(QtWidgets.QMenu):
            def exec_(self_inner, *a, **k):  # noqa: N805
                for act in self_inner.actions():
                    texts.append(act.text())
                    if act.text() == trigger:
                        act.trigger()
                return None

        orig_menu, orig_index_at = QtWidgets.QMenu, view.indexAt
        QtWidgets.QMenu = _RecordingMenu
        view.indexAt = lambda pos: idx
        try:
            self.browser._on_row_context_menu(QtCore.QPoint(1, 1))
        finally:
            QtWidgets.QMenu = orig_menu
            view.indexAt = orig_index_at
        return texts

    def test_copy_puts_the_rows_snippet_on_the_clipboard(self):
        QtWait.require_clipboard(self)  # the shared OS-resource probe
        clipboard = QtWidgets.QApplication.clipboard()
        clipboard.setText("")
        texts = self._menu("alpha", trigger="Copy launch code")
        self.assertIn("Copy launch code", texts)
        code = clipboard.text()
        self.assertTrue(code.startswith("# Launch 'alpha' standalone"), code)
        # The Launch button's options travel with it.
        theme = self.browser._cmb_theme.currentText()
        self.assertIn(f"handler.launch('alpha', theme={theme!r})", code)
        self.assertEqual(
            self.browser.footer.statusText(), "Copied launch code for alpha"
        )

    def test_the_browser_can_copy_its_own_launch_code(self):
        QtWait.require_clipboard(self)  # the shared OS-resource probe
        clipboard = QtWidgets.QApplication.clipboard()
        clipboard.setText("")
        self._menu("ui_browser", trigger="Copy launch code")
        self.assertIn("handler.sb.editors.show('ui_browser')", clipboard.text())

    def test_no_action_when_the_handler_offers_no_code(self):
        from unittest import mock

        with mock.patch.object(UiHandler, "launch_code", return_value=None):
            texts = self._menu("alpha")
        self.assertNotIn("Copy launch code", texts)

    def test_open_as_is_offered_only_where_persistence_applies(self):
        """Persistence is the UI handler's; an editor ignores it."""
        self.assertIn("Open as", self._menu("alpha"))
        editor_texts = self._menu("style_editor")
        self.assertIn("Copy launch code", editor_texts)
        self.assertNotIn("Open as", editor_texts)

    def test_focus_goes_through_the_rows_handler(self):
        from unittest import mock

        from uitk.handlers.editor_handler import EditorHandler

        self.sb.handlers.editor.launch("style_editor")
        with mock.patch.object(EditorHandler, "focus", autospec=True) as focus:
            self.browser._focus("style_editor")
        focus.assert_called_once_with(self.sb.handlers.editor, "style_editor")
        self.sb.handlers.editor.close("style_editor")


class PersistenceOverride(BrowserBase):
    """Global default + per-entry override for window persistence.

    "sticky" -> hide button (stays open); "transient" -> pin button (auto-hides
    with the marking menu); "context" (the default) means "no user choice", so
    each window keeps its own default. Both values live on the UI *handler* —
    the browser is only the front end — which is what makes a choice reach
    marking-menu windows and already-open ones rather than the next browser
    launch alone.
    """

    def setUp(self):
        super().setUp()
        # Handler config is persisted (QSettings) and outlives the per-test
        # Switchboard, so clear the two keys this class writes.
        self._reset_persistence()
        self.addCleanup(self._reset_persistence)

    @property
    def handler(self):
        return self.sb.handlers.ui

    def _reset_persistence(self):
        handler = self.handler
        handler.config.setValue(
            UiHandler.WINDOW_PERSISTENCE_KEY, UiHandler.PERSISTENCE_CONTEXT
        )
        for name in ("alpha", "beta", "gamma"):
            handler.config.remove(handler._persistence_key(name))

    def _label(self, value):
        return self.browser._persistence_label(value)

    def test_default_global_is_context(self):
        # Fresh (cleared) settings -> "Default (context)", which preserves each
        # launch context's established behavior (no silent chrome change).
        self.assertEqual(self.browser._global_persistence(), PERSISTENCE_CONTEXT)
        self.assertEqual(PERSISTENCE_DEFAULT, PERSISTENCE_CONTEXT)
        self.assertEqual(
            self.browser._cmb_persistence.currentText(),
            self._label(PERSISTENCE_CONTEXT),
        )

    def test_launch_options_none_by_default(self):
        # Context default -> the resolved value handed to the handler is None.
        self.assertIsNone(self.browser.launch_options().persistence)

    def test_global_combo_change_persists(self):
        # uitk ComboBox emits currentTextChanged on index change (user selection),
        # not on programmatic setCurrentText — drive it via the index.
        combo = self.browser._cmb_persistence
        combo.setCurrentIndex(combo.findText(self._label(PERSISTENCE_STICKY)))
        QtWidgets.QApplication.processEvents()
        # Stored on the HANDLER, not the browser's own branch — that's what
        # makes it govern marking-menu windows too.
        self.assertEqual(self.handler.window_persistence, PERSISTENCE_STICKY)
        self.assertEqual(self.browser._global_persistence(), PERSISTENCE_STICKY)
        self.assertEqual(self.browser.launch_options().persistence, PERSISTENCE_STICKY)

    def test_resolve_prefers_entry_override(self):
        self.handler.window_persistence = PERSISTENCE_TRANSIENT
        self.browser._set_entry_persistence("alpha", PERSISTENCE_STICKY)
        # alpha overridden; beta follows the global default.
        self.assertEqual(self.browser._resolve_persistence("alpha"), PERSISTENCE_STICKY)
        self.assertEqual(
            self.browser._resolve_persistence("beta"), PERSISTENCE_TRANSIENT
        )

    def test_resolve_context_returns_none(self):
        # Global "context" with no override -> None (keep context chrome).
        self.assertEqual(self.browser._global_persistence(), PERSISTENCE_CONTEXT)
        self.assertIsNone(self.browser._resolve_persistence("alpha"))
        self.assertIsNone(self.browser._resolve_persistence(None))

    def test_clear_override_follows_default(self):
        self.handler.window_persistence = PERSISTENCE_STICKY
        self.browser._set_entry_persistence("alpha", PERSISTENCE_TRANSIENT)
        self.assertEqual(
            self.browser._entry_persistence_override("alpha"), PERSISTENCE_TRANSIENT
        )
        self.browser._set_entry_persistence("alpha", None)
        self.assertIsNone(self.browser._entry_persistence_override("alpha"))
        # Cleared -> follows the global default (sticky here).
        self.assertEqual(self.browser._resolve_persistence("alpha"), PERSISTENCE_STICKY)

    def test_persistence_key_is_host_namespaced(self):
        key = self.handler._persistence_key("alpha")
        self.assertTrue(key.startswith("persistence_override/"))
        # Reuses the Switchboard host-namespacing SSoT so Maya/Blender sessions
        # can't collide on a same-named entry via the shared (org, app) store.
        self.assertTrue(key.endswith(self.sb._host_namespaced_branch("alpha")))

    def test_effective_default_reports_the_window_default(self):
        """The row menu's "Default (…)" must name what Default actually does,
        not echo the opaque "context" sentinel."""
        handler = self.handler
        ui = self.sb.loaded_ui.alpha  # load it so the hook can read its tags
        self.assertIsNotNone(ui)
        handler.default_persistence = lambda _ui: PERSISTENCE_STICKY
        self.addCleanup(lambda: handler.__dict__.pop("default_persistence", None))
        self.assertEqual(self.browser._effective_default("alpha"), PERSISTENCE_STICKY)
        # A global choice outranks the per-window default and is what shows.
        handler.window_persistence = PERSISTENCE_TRANSIENT
        self.assertEqual(
            self.browser._effective_default("alpha"), PERSISTENCE_TRANSIENT
        )

    def test_restore_defaults_persists_the_combo_reset(self):
        """*Restore Defaults* must write through, not just move the display.

        Bug: ``_BrowserState.reset`` used ``setCurrentText``, and uitk's
        ComboBox blocks that setter's signals — so the combo showed the default
        while the stored value kept the old choice until the next restart.
        Same gap hit the theme combo.
        """
        combo = self.browser._cmb_persistence
        combo.setCurrentIndex(combo.findText(self._label(PERSISTENCE_STICKY)))
        QtWidgets.QApplication.processEvents()
        self.assertEqual(self.handler.window_persistence, PERSISTENCE_STICKY)

        self.browser.state.reset(combo)
        QtWidgets.QApplication.processEvents()
        self.assertEqual(combo.currentText(), self._label(PERSISTENCE_CONTEXT))
        self.assertEqual(self.handler.window_persistence, PERSISTENCE_CONTEXT)

    def test_effective_default_falls_back_for_an_unloaded_entry(self):
        """No widget -> no tags to read, so it honestly reports "context"."""
        self.assertEqual(self.browser._effective_default("gamma"), PERSISTENCE_CONTEXT)

    def test_legacy_browser_keys_migrate_to_the_handler(self):
        """Choices stored while the browser owned the keys must survive the
        move to handler ownership rather than silently resetting."""
        legacy_key = f"persistence_override/{self.sb._host_namespaced_branch('alpha')}"
        self.browser._settings.setValue("opt_persistence", PERSISTENCE_TRANSIENT)
        self.browser._settings.setValue(legacy_key, PERSISTENCE_STICKY)

        self.browser._migrate_browser_persistence()

        self.assertEqual(self.handler.window_persistence, PERSISTENCE_TRANSIENT)
        self.assertEqual(self.handler.persistence_override("alpha"), PERSISTENCE_STICKY)
        # Originals dropped so the migration is one-shot.
        self.assertIsNone(self.browser._settings.value("opt_persistence", None))
        self.assertIsNone(self.browser._settings.value(legacy_key, None))

    def test_launch_forwards_resolved_override(self):
        from unittest import mock

        self.handler.window_persistence = PERSISTENCE_CONTEXT
        self.browser._set_entry_persistence("alpha", PERSISTENCE_TRANSIENT)
        entry = self.browser._model.entry_for_name("alpha")
        with mock.patch.object(entry.handler, "launch") as launch:
            self.browser._launch("alpha")
        launch.assert_called_once()
        self.assertEqual(
            launch.call_args.kwargs.get("persistence"), PERSISTENCE_TRANSIENT
        )

    def test_launch_forwards_none_for_context_default(self):
        from unittest import mock

        # Global context, no override -> forward persistence=None so the
        # handler keeps the launch context's chrome.
        entry = self.browser._model.entry_for_name("beta")
        with mock.patch.object(entry.handler, "launch") as launch:
            self.browser._launch("beta")
        launch.assert_called_once()
        self.assertIsNone(launch.call_args.kwargs.get("persistence"))

    def test_context_menu_open_as_builds_and_sets_override(self):

        view = self.browser._view
        idx = view.model().index(0, 0)
        name = idx.data(SwitchboardBrowserModel.NameRole)

        # Capture the parent menu's action texts INSIDE exec_ (the parent is
        # alive there). Child submenu objects are torn down aggressively under
        # PySide6 + offscreen QPA, so we assert on the parent's texts only.
        result = {}

        class _RecordingMenu(QtWidgets.QMenu):
            def exec_(self_inner, *a, **k):  # noqa: N805
                result["texts"] = [x.text() for x in self_inner.actions()]
                return None

        orig_menu = QtWidgets.QMenu
        orig_index_at = view.indexAt
        QtWidgets.QMenu = _RecordingMenu
        view.indexAt = lambda pos: idx
        try:
            # Construction must not raise, and the "Open as" submenu must appear.
            self.browser._on_row_context_menu(QtCore.QPoint(1, 1))
        finally:
            QtWidgets.QMenu = orig_menu
            view.indexAt = orig_index_at

        self.assertIn("Open as", result.get("texts", []))
        # The action the submenu wires to writes the per-entry override.
        self.browser._set_entry_persistence(name, PERSISTENCE_TRANSIENT)
        self.assertEqual(
            self.browser._entry_persistence_override(name), PERSISTENCE_TRANSIENT
        )

    def test_preset_roundtrip_persistence(self):
        self.handler.window_persistence = PERSISTENCE_TRANSIENT
        self.browser._cmb_persistence.blockSignals(True)
        self.browser._cmb_persistence.setCurrentText(self._label(PERSISTENCE_TRANSIENT))
        self.browser._cmb_persistence.blockSignals(False)

        data = self.browser._export_preset_data()
        self.assertEqual(data["launch"]["persistence"], PERSISTENCE_TRANSIENT)

        # Flip the live state, then import the captured preset back.
        self.handler.window_persistence = PERSISTENCE_CONTEXT
        self.browser._import_preset_data(data)
        self.assertEqual(self.handler.window_persistence, PERSISTENCE_TRANSIENT)
        self.assertEqual(
            self.browser._cmb_persistence.currentText(),
            self._label(PERSISTENCE_TRANSIENT),
        )


class ShortcutActions(BrowserBase):
    """The row menu's desktop-launcher actions: offered for an entry whose
    handler says it can make one (the optional ``can_create_shortcut``), and
    written through that handler's ``create_shortcut``. Any handler kind can
    offer them; the UI handler stands in here."""

    _menu = LaunchCodeAction._menu

    def setUp(self):
        from unittest import mock

        super().setUp()
        self.created = []
        self.fail_with = None

        def can(handler, name):
            if name == "gamma":
                raise RuntimeError("a broken handler")
            return name == "alpha"

        def create(handler, name, location):
            self.cursors.append(self._cursor())
            if self.fail_with:
                raise self.fail_with
            self.created.append((name, location))
            return f"C:/Desktop/{name}.lnk"

        self.cursors = []
        self.cursor_before = self._cursor()

        for attr, fn in (("can_create_shortcut", can), ("create_shortcut", create)):
            patcher = mock.patch.object(UiHandler, attr, new=fn, create=True)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _labels(self):
        from uitk.widgets.editors.switchboard_browser.launch import SHORTCUT_ACTIONS

        return [label for _location, label in SHORTCUT_ACTIONS]

    @staticmethod
    def _cursor():
        cursor = QtWidgets.QApplication.overrideCursor()
        return None if cursor is None else cursor.shape()

    def test_offered_where_the_handler_can_make_one(self):
        texts = self._menu("alpha")
        for label in self._labels():
            self.assertIn(label, texts)
        beta = self._menu("beta")
        self.assertFalse(set(self._labels()) & set(beta))

    def test_a_broken_handler_offers_none(self):
        self.assertFalse(set(self._labels()) & set(self._menu("gamma")))

    def test_the_action_writes_it_and_says_where(self):
        desktop, start_menu = self._labels()
        self._menu("alpha", trigger=start_menu)
        self.assertEqual(self.created, [("alpha", "start_menu")])
        self.assertEqual(
            self.browser.footer.statusText(),
            "Shortcut created: C:/Desktop/alpha.lnk",
        )
        # Busy while it writes (the import check starts a Python), and the
        # cursor stack is left as it was found.
        self.assertEqual(self.cursors, [QtCore.Qt.WaitCursor])
        self.assertEqual(self._cursor(), self.cursor_before)

    def test_a_refusal_is_shown_not_raised(self):
        from unittest import mock

        self.fail_with = RuntimeError("alpha does not import from the desktop")
        shown = []
        with mock.patch.object(
            type(self.browser.sb),
            "message_box",
            new=lambda sb, *args, **kwargs: shown.append(args),
        ):
            self._menu("alpha", trigger=self._labels()[0])
        self.assertEqual(self.created, [])
        self.assertEqual(
            shown,
            [
                (
                    "<b>No shortcut created</b><br>"
                    "alpha: alpha does not import from the desktop",
                    "Ok",
                )
            ],
        )
        self.assertEqual(self._cursor(), self.cursor_before)


if __name__ == "__main__":
    unittest.main()
