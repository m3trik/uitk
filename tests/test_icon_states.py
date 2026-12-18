# !/usr/bin/python
# coding=utf-8
"""Unit tests for IconStates and IconManager color pinning.

Regression focus: stateful (color-coded) icons must render their state
color from the moment the UI is built — the first theme sweep of a session
used to repaint them with the plain theme color, leaving every state
toggle "out of sync until first click".

Run standalone: python -m tests.test_icon_states
"""

import unittest

from conftest import QtBaseTestCase, setup_qt_application

# Ensure QApplication exists before importing Qt widgets
app = setup_qt_application()

from qtpy import QtWidgets, QtCore

from uitk.managers.icon_manager import IconManager
from uitk.widgets.mixins.icon_states import IconStates


OFF = "#5285a6"
ACTIVE = "#e06c6c"
THEME = "#c8c8c8"


def _icon_image(widget):
    """The widget's current icon rendered at its iconSize, as a QImage."""
    size = widget.iconSize()
    return widget.icon().pixmap(size).toImage()


def _reference_image(name, widget, color):
    """A fresh IconManager render of *name* at the widget's iconSize."""
    size = widget.iconSize()
    icon = IconManager.get(name, (size.width(), size.height()), color)
    return icon.pixmap(size).toImage()


class IconTestCase(QtBaseTestCase):
    """Isolates IconManager's class-level default color per test."""

    def setUp(self):
        super().setUp()
        self._saved_default = IconManager._default_color
        IconManager.set_default_color(None)

    def tearDown(self):
        IconManager.set_default_color(self._saved_default)
        super().tearDown()


class TestDisabledGlyph(IconTestCase):
    """A disabled widget's icon fades in its own color; the style's generated
    disabled pixmap kept full opacity and retinted it toward the palette."""

    @staticmethod
    def _ink(image):
        """The most opaque pixel: ``(alpha, rgb name)``."""
        best = (0, "")
        for x in range(image.width()):
            for y in range(image.height()):
                color = image.pixelColor(x, y)
                if color.alpha() > best[0]:
                    best = (color.alpha(), color.name())
        return best

    def test_a_disabled_icon_fades_its_glyph(self):
        from qtpy import QtGui

        icon = IconManager.get("close", (16, 16), "#dcdcdc")
        size = QtCore.QSize(16, 16)
        normal = self._ink(icon.pixmap(size, QtGui.QIcon.Normal).toImage())
        disabled = self._ink(icon.pixmap(size, QtGui.QIcon.Disabled).toImage())
        self.assertLess(disabled[0], normal[0] * 0.6, "the glyph recedes")
        self.assertEqual(disabled[1], normal[1], "in its own color")


class TestIconManagerPinning(IconTestCase):
    """Explicitly-colored icons must survive theme sweeps; theme-managed
    icons must keep following them."""

    def test_explicit_color_survives_theme_sweep(self):
        root = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(root)
        pinned_btn = QtWidgets.QPushButton(root)
        themed_btn = QtWidgets.QPushButton(root)
        layout.addWidget(pinned_btn)
        layout.addWidget(themed_btn)

        IconManager.set_icon(pinned_btn, "target", size=(15, 15), color=OFF)
        IconManager.set_icon(themed_btn, "cube", size=(15, 15))

        IconManager.update_widget_icons(root, THEME)

        self.assertEqual(
            _icon_image(pinned_btn),
            _reference_image("target", pinned_btn, OFF),
            "theme sweep must not repaint a pinned (explicitly colored) icon",
        )
        self.assertEqual(
            _icon_image(themed_btn),
            _reference_image("cube", themed_btn, THEME),
            "theme sweep must still update theme-managed icons",
        )

    def test_theme_managed_call_clears_the_pin(self):
        root = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(root)
        btn = QtWidgets.QPushButton(root)
        layout.addWidget(btn)

        IconManager.set_icon(btn, "target", size=(15, 15), color=OFF)
        # Back under theme management (the reset-to-theme contract).
        IconManager.set_icon(btn, "target", size=(15, 15))

        IconManager.update_widget_icons(root, THEME)

        self.assertEqual(
            _icon_image(btn),
            _reference_image("target", btn, THEME),
            "a theme-managed set_icon call must unpin the widget",
        )

    def test_pin_recorded_in_registry_for_refits(self):
        """OptionBox._update_sizing reads name+color from the registry —
        both must reflect the latest swap so a re-fit re-renders faithfully."""
        btn = self.track_widget(QtWidgets.QPushButton())
        IconManager.set_icon(btn, "target", size=(15, 15), color=ACTIVE)
        info = IconManager.registered_info(btn)
        self.assertIsNotNone(info)
        self.assertEqual(info["name"], "target")
        self.assertEqual(info["color"], ACTIVE)

        IconManager.set_icon(btn, "cube", size=(15, 15))
        info = IconManager.registered_info(btn)
        self.assertIsNone(info["color"], "auto-theme call must clear the pin")

    def test_registered_info_rejects_unowned_entry(self):
        """An info entry the weak registry doesn't attribute to THIS widget
        (dead widget, recycled id) must not be trusted — it would render a
        wrong icon/pinned color onto the new widget."""
        btn = self.track_widget(QtWidgets.QPushButton())
        # Fabricate the hazard: an entry under this widget's id with no
        # matching weak-registry owner.
        IconManager._widget_icons.pop(id(btn), None)
        IconManager._widget_icon_info[id(btn)] = {
            "name": "cube",
            "size": (15, 15),
            "color": ACTIVE,
        }
        try:
            self.assertIsNone(IconManager.registered_info(btn))
        finally:
            IconManager._widget_icon_info.pop(id(btn), None)

    def test_theme_sweep_purges_orphaned_side_entries(self):
        """Entries whose widgets died (and were dropped by the weak
        registry) must be purged by the sweep — they leaked per dead
        widget and could be wrongly matched by a recycled id."""
        import gc

        root = self.track_widget(QtWidgets.QWidget())
        btn = QtWidgets.QPushButton()
        IconManager.set_icon(btn, "target", size=(15, 15), color=OFF)
        dead_id = id(btn)
        self.assertIn(dead_id, IconManager._widget_icon_info)

        del btn
        gc.collect()  # drop the weak-registry entry
        self.assertNotIn(dead_id, IconManager._widget_icons)

        IconManager.update_widget_icons(root, THEME)
        self.assertNotIn(
            dead_id,
            IconManager._widget_icon_info,
            "the sweep must purge info entries orphaned by widget death",
        )
        self.assertNotIn(dead_id, IconManager._last_update_color)


class TestIconStates(IconTestCase):
    """The shared state-cycling behavior."""

    def _states(self, log):
        return [
            {
                "icon": "target",
                "color": OFF,
                "tooltip": "off-state",
                "callback": lambda: log.append("to-on"),
            },
            {
                "icon": "target",
                "color": ACTIVE,
                "tooltip": "on-state",
                "callback": lambda: log.append("to-off"),
            },
        ]

    def test_attach_applies_state_zero_visuals(self):
        log = []
        btn = self.track_widget(QtWidgets.QPushButton())
        btn.setIconSize(QtCore.QSize(15, 15))
        IconStates(self._states(log), widget=btn)

        self.assertEqual(btn.toolTip(), "off-state")
        self.assertEqual(
            _icon_image(btn),
            _reference_image("target", btn, OFF),
            "attaching must render the current state's color immediately",
        )
        self.assertEqual(log, [], "attaching must not fire state callbacks")

    def test_activate_runs_callback_then_advances(self):
        log = []
        btn = self.track_widget(QtWidgets.QPushButton())
        btn.setIconSize(QtCore.QSize(15, 15))
        cycle = IconStates(self._states(log), widget=btn)

        cycle.activate()
        self.assertEqual(log, ["to-on"])
        self.assertEqual(cycle.current_state, 1)
        self.assertEqual(btn.toolTip(), "on-state")

        cycle.activate()
        self.assertEqual(log, ["to-on", "to-off"])
        self.assertEqual(cycle.current_state, 0)

    def test_callback_assigning_state_supersedes_auto_advance(self):
        """The app-state-sync pattern: the callback places every toggle
        (including the clicked one) on the correct state — a blind
        auto-advance on top would overshoot it."""
        btn = self.track_widget(QtWidgets.QPushButton())
        btn.setIconSize(QtCore.QSize(15, 15))

        cycle = IconStates(
            [
                {"icon": "target", "callback": lambda: setattr_state(1)},
                {"icon": "target", "callback": lambda: setattr_state(0)},
            ],
            widget=btn,
        )

        def setattr_state(index):
            cycle.current_state = index

        cycle.activate()
        self.assertEqual(
            cycle.current_state,
            1,
            "explicit set inside the callback must not be advanced past",
        )
        cycle.activate()
        self.assertEqual(cycle.current_state, 0)

    def test_programmatic_set_applies_visuals_without_callbacks(self):
        log = []
        btn = self.track_widget(QtWidgets.QPushButton())
        btn.setIconSize(QtCore.QSize(15, 15))
        cycle = IconStates(self._states(log), widget=btn)

        cycle.current_state = 1

        self.assertEqual(log, [], "programmatic sync must not fire callbacks")
        self.assertEqual(btn.toolTip(), "on-state")
        self.assertEqual(_icon_image(btn), _reference_image("target", btn, ACTIVE))

    def test_on_change_hook_and_notify_suppression(self):
        seen = []
        cycle = IconStates(
            [{"icon": "target"}, {"icon": "target"}], on_change=seen.append
        )
        cycle.current_state = 1
        self.assertEqual(seen, [1])
        cycle.set_current_state(0, notify=False)
        self.assertEqual(seen, [1], "notify=False must skip the on_change hook")
        self.assertEqual(cycle.current_state, 0)

    def test_fallback_callback_used_when_state_has_none(self):
        log = []
        cycle = IconStates([{"icon": "target"}, {"icon": "target"}])
        cycle.activate(fallback=lambda: log.append("fallback"))
        self.assertEqual(log, ["fallback"])
        self.assertEqual(cycle.current_state, 1)

    def test_a_switch_built_from_states_looks_as_every_toggle(self):
        """A state marked ``checked`` (True or False) takes a switch's look:
        the theme's check color and the highlight frame, or its off color and
        none, repainted on a theme change, where a hex color would stay."""
        from uitk.themes.style_sheet import StyleSheet
        from uitk.widgets.mixins.switch_look import SwitchLook

        host = self.track_widget(QtWidgets.QWidget())
        btn = QtWidgets.QPushButton(host)
        btn.setIconSize(QtCore.QSize(15, 15))
        cycle = IconStates(
            [
                {"icon": "target", "checked": False},
                {"icon": "target", "checked": True},
            ],
            widget=btn,
        )

        def theme_color(token):
            return IconManager._normalize_color(
                StyleSheet.resolve_variable(token, btn)
            )

        for theme in ("dark", "light"):
            StyleSheet().set(host, theme=theme)
            cycle.set_current_state(0)
            self.assertEqual(
                _icon_image(btn),
                _reference_image("target", btn, theme_color("ICON_OFF")),
                f"{theme}: the off state is the theme's off color",
            )
            self.assertFalse(SwitchLook.is_checked(btn))
            cycle.set_current_state(1)
            self.assertEqual(
                _icon_image(btn),
                _reference_image("target", btn, theme_color("ICON_CHECKED")),
                f"{theme}: the on state is the theme's check color",
            )
            self.assertTrue(SwitchLook.is_checked(btn))
        StyleSheet().set(host, theme="dark")
        self.assertEqual(
            _icon_image(btn),
            _reference_image("target", btn, theme_color("ICON_CHECKED")),
            "a theme change repaints the state's color",
        )


class TestStatefulActionSurvivesThemeSweep(IconTestCase):
    """End-to-end regression: an ActionOption's state color must survive the
    first theme pass of a session (the original out-of-sync bug)."""

    def test_state_color_survives_sweep(self):
        from uitk.widgets.optionBox.options.action import ActionOption

        root = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(root)

        opt = ActionOption(
            states=[
                {"icon": "filter", "color": ACTIVE, "tooltip": "on"},
                {"icon": "filter", "color": OFF, "tooltip": "off"},
            ],
            settings_key=False,
        )
        button = opt.widget  # create + attach (renders state 0)
        layout.addWidget(button)

        # First style application of a session.
        IconManager.update_widget_icons(root, THEME)

        self.assertEqual(
            _icon_image(button),
            _reference_image("filter", button, ACTIVE),
            "the first theme sweep must not wipe the state color",
        )
        self.assertEqual(button.toolTip(), "on")


class TestFooterStatefulButton(IconTestCase):
    """Footer.add_action_button(states=...) — the centralized replacement
    for hand-rolled footer toggle color dances."""

    def _footer(self):
        from uitk.widgets.footer import Footer

        return self.track_widget(Footer(add_size_grip=False))

    def test_states_render_immediately_and_cycle_on_click(self):
        log = []
        footer = self._footer()
        btn = footer.add_action_button(
            states=[
                {
                    "icon": "target",
                    "color": OFF,
                    "tooltip": "multi",
                    "callback": lambda: log.append(True),
                },
                {
                    "icon": "target",
                    "color": ACTIVE,
                    "tooltip": "single",
                    "callback": lambda: log.append(False),
                },
            ],
        )

        self.assertTrue(hasattr(btn, "icon_states"))
        self.assertEqual(btn.toolTip(), "multi")
        self.assertEqual(
            _icon_image(btn),
            _reference_image("target", btn, OFF),
            "footer state button must be color-coded from creation",
        )

        btn.click()
        self.assertEqual(log, [True])
        self.assertEqual(btn.icon_states.current_state, 1)
        self.assertEqual(btn.toolTip(), "single")

    def test_programmatic_sync_tracks_external_state(self):
        footer = self._footer()
        btn = footer.add_action_button(
            states=[
                {"icon": "target", "color": OFF, "tooltip": "multi"},
                {"icon": "target", "color": ACTIVE, "tooltip": "single"},
            ],
        )
        btn.icon_states.current_state = 1
        self.assertEqual(btn.toolTip(), "single")
        self.assertEqual(_icon_image(btn), _reference_image("target", btn, ACTIVE))


class TestRegisterIconDirInvalidatesCache(IconTestCase):
    """register_icon_dir must invalidate the name-keyed caches so a dir
    registered after a name was already resolved actually overrides it."""

    def setUp(self):
        super().setUp()
        self._saved_dirs = list(IconManager._icon_dirs)
        IconManager.clear_cache()

    def tearDown(self):
        IconManager._icon_dirs[:] = self._saved_dirs
        IconManager.clear_cache()
        super().tearDown()

    def test_override_dir_takes_effect_after_prior_resolution(self):
        import tempfile
        from pathlib import Path

        # An SVG whose colorized bounding fill differs from the packaged glyph.
        override_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
            '<rect x="0" y="0" width="16" height="16" fill="#ffffff"/></svg>'
        )
        name = "save"  # a name that also exists in the packaged icon set

        with tempfile.TemporaryDirectory() as tmp:
            svg_path = Path(tmp) / f"{name}.svg"
            svg_path.write_text(override_svg, encoding="utf-8")

            # Resolve+cache the packaged version first.
            IconManager.get(name, (16, 16), "#000000")
            self.assertIn(name, IconManager._svg_cache)
            packaged_svg = IconManager._svg_cache[name]

            # Register the override dir AFTER the name was already resolved.
            IconManager.register_icon_dir(tmp)

            # Caches must have been dropped so the override is now picked up.
            self.assertNotIn(name, IconManager._svg_cache)
            resolved = IconManager._load_svg_content(name)
            self.assertEqual(resolved, override_svg)
            self.assertNotEqual(resolved, packaged_svg)


class TestSetLabelIcon(IconTestCase):
    """set_label_icon composites a themed icon into a text-only widget (QLabel
    has no setIcon) via rich text, preserving the plain text out-of-band."""

    def test_composites_icon_into_richtext(self):
        lbl = self.track_widget(QtWidgets.QLabel("textures"))
        IconManager.set_label_icon(lbl, "folder")

        self.assertEqual(lbl.textFormat(), QtCore.Qt.RichText)
        self.assertIn("<img", lbl.text())
        self.assertIn("base64,", lbl.text(), "icon must embed as a self-contained URI")
        self.assertIn("textures", lbl.text())

    def test_preserves_plain_text_on_property(self):
        lbl = self.track_widget(QtWidgets.QLabel("textures"))
        IconManager.set_label_icon(lbl, "folder")
        self.assertEqual(lbl.property("iconLabelText"), "textures")

    def test_reapplication_is_idempotent(self):
        """Rebuilt-on-show menus may re-icon the same row — markup must not nest."""
        lbl = self.track_widget(QtWidgets.QLabel("textures"))
        IconManager.set_label_icon(lbl, "folder")
        IconManager.set_label_icon(lbl, "folder")
        self.assertEqual(lbl.text().count("<img"), 1)
        self.assertEqual(lbl.property("iconLabelText"), "textures")

    def test_escapes_html_in_text(self):
        lbl = self.track_widget(QtWidgets.QLabel("R&D <build>"))
        IconManager.set_label_icon(lbl, "folder")
        self.assertIn("&amp;", lbl.text())
        self.assertIn("&lt;build&gt;", lbl.text())
        # The un-escaped original is still recoverable off the property.
        self.assertEqual(lbl.property("iconLabelText"), "R&D <build>")

    def test_missing_icon_leaves_plain_text(self):
        lbl = self.track_widget(QtWidgets.QLabel("textures"))
        IconManager.set_label_icon(lbl, "definitely_not_an_icon_name")
        self.assertNotIn("<img", lbl.text())
        self.assertEqual(lbl.text(), "textures")

    def test_does_not_enable_mouse_tracking(self):
        """Regression: rich text makes QLabel auto-enable mouse tracking, which
        floods uitk's MouseTracking with button-less MouseMove events and
        collapses ExpandableList/marking-menu hover on the first micro-move.
        The iconified label must keep the plain-item baseline (tracking off,
        no text interaction)."""
        lbl = self.track_widget(QtWidgets.QLabel("textures"))
        IconManager.set_label_icon(lbl, "folder")
        self.assertFalse(
            lbl.hasMouseTracking(),
            "icon-composited label must not enable mouse tracking",
        )
        self.assertEqual(lbl.textInteractionFlags(), QtCore.Qt.NoTextInteraction)


if __name__ == "__main__":
    unittest.main(verbosity=2)
