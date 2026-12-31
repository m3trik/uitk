# !/usr/bin/python
# coding=utf-8
"""UITK - User Interface Toolkit for Qt/PySide applications.

A Qt UI framework for Designer ``.ui`` files or widget trees built in code
(``sb.register_ui``), with:
- Dynamic UI loading via Switchboard
- Custom widget classes with enhanced functionality
- Automatic signal-slot connection management
- Theme and style management
- State persistence and settings

Example:
    Basic usage with Switchboard::

        from uitk import Switchboard

        sb = Switchboard(ui_source="my_app.ui", slot_source=MySlots)
        ui = sb.loaded_ui.my_app
        ui.show(app_exec=True)

    Using individual widgets::

        from uitk.widgets.pushButton import PushButton

        button = PushButton("Click Me")
        button.menu.add("Option 1")  # Built-in menu support

Key Modules:
    switchboard: Dynamic UI loader and event handler (also home of the
        ``Signals`` slot-annotation decorator, in ``switchboard.slots``)
    events: Event filters and mouse tracking utilities
    widgets: Enhanced Qt widget classes with mixins
    managers: Standalone services (settings, state, values, presets,
        icons, shortcuts, file registries) consumed compositionally
        across the package
    themes: QSS-based theming — the ``StyleSheet`` engine + ``style.qss``

Attributes:
    __version__: Current package version string.
"""

import importlib

from pythontk.core_utils.module_resolver import (
    MovedImportError,
    MovedNameError,
    bootstrap_package,
)

__package__ = "uitk"
__version__ = "1.15.0"


DEFAULT_INCLUDE = {
    # Standalone-process bootstrap (kept Switchboard-free so high-DPI setup
    # can run before any Qt machinery loads).
    "_bootstrap": "Bootstrap",
    # Switchboard symbols are mapped to their specific composition modules
    # (rather than the package facade) to preserve per-symbol lazy loading.
    # `from uitk import Signals` should not drag in the Switchboard machinery.
    "switchboard._core": "Switchboard",
    "switchboard.slots": ["Signals", "SlotWrapper", "Cancelable"],
    "switchboard.shortcuts": "Shortcut",
    "events": ["EventFactoryFilter", "MouseTracking", "TreeDragReparentFilter"],
    # Launchable-entry handlers. ``UiHandler`` / ``ExternalAppHandler`` are what a
    # DCC host composes its handler set from (the DCC-specific ones subclass
    # ``UiHandler`` downstream), so they belong on the package namespace like every
    # other public class — consumers must not reach into ``uitk.handlers.*``.
    "handlers.base_handler": "BaseHandler",
    "handlers.handler_entry": "HandlerEntry",
    "handlers.ui_handler": "UiHandler",
    "handlers.external_app_handler": "ExternalAppHandler",
    "handlers.editor_handler": "EditorHandler",
    # ``.ui`` compilation and the two loaders (compiled ``_ui.py`` / runtime).
    "compile": ["UiCompiler", "PrecompileJob"],
    "loaders": ["CompiledLoader", "RuntimeLoader"],
    # Qt Designer widget-box registrar (`python -m uitk.designer`).
    "designer._designer": ["DesignerPlugin", "DesignerWidget"],
    "widgets.marking_menu._marking_menu": "MarkingMenu",
    # What a marking menu asks of the application hosting it, and the plain-Qt
    # answers a host adapter subclasses (mtk/btk ``*MarkingMenuHost``).
    "widgets.marking_menu.marking_menu_host": [
        "MarkingMenuHost",
        "MarkingMenuLaunchHost",
        "PureMarkingMenuHost",
    ],
    "widgets.marking_menu._resolver": "MenuResolver",
    # Widgets
    "widgets.attribute_window": "AttributeWindow",
    # AttributeSpec (Qt-free, ``uitk.bridge.attribute_spec``) + the kind-handler
    # registry (``uitk.bridge.spec``) so the AttributeWindow panels and the DCC
    # bridges share one source of truth.
    "bridge.attribute_spec": "AttributeSpec",
    "bridge.spec": [
        "KindHandler",
        "KindFactory",
    ],
    # The rest of the bridge surface a CONSUMER needs, mapped per module so the
    # laziness ``uitk.bridge`` was built for survives the promotion: reaching
    # ``Parameters`` must not charge the caller ``bridge.slots`` and its widget
    # tree. Here rather than left to ``from uitk.bridge import ...`` because a
    # tentacle slot module may not deep-import (``test_dcc_invariants``
    # .TestSlotImportDiscipline) -- it reaches uitk through ``self.sb``, which
    # resolves exactly this namespace.
    "bridge.parameters": ["Parameters", "ParamRegistry"],
    "bridge.slots": "ParamPanelSlots",
    "bridge.tooltip": "Tooltip",
    "widgets.checkBox": "CheckBox",
    "widgets.collapsableGroup": "CollapsableGroup",
    "widgets.log_pane": "LogPane",
    "widgets.colorSwatch": "ColorSwatch",
    "widgets.gradient_slider": "GradientSlider",
    # An image to inspect (zoom, pan, overlays, a wipe, draw tools) and two compared.
    "widgets.image_view": ["ImageView", "ImageTool"],
    "widgets.compare_view": "CompareView",
    "widgets.editors.color_editor": [
        "ColorEditor",
        "ColorEditorPopup",
        "ColorRampEditor",
        "RampPreview",
        "PulseWaveform",
        "FadeWaveform",
    ],
    "widgets.editors.color_mapping_editor": [
        "ColorMappingEditor",
        "ColorMappingDialog",
    ],
    "widgets.editors.editor_panel": "EditorPanel",
    # Affix-field rows in a Menu editing any ptk.NamingConvention-shaped store.
    "widgets.editors.naming_convention_editor": "NamingConventionEditor",
    "widgets.editors.preset_editor": "PresetEditor",
    "widgets.editors.switchboard_browser.external_app_hub": "ExternalAppHub",
    # Qt-free: what a host's hotkey-collision checker returns to ShortcutEditor.
    "widgets.editors.shortcut_editor.collision_conflict": "CollisionConflict",
    "widgets.comboBox": "ComboBox",
    "widgets.doubleSpinBox": "DoubleSpinBox",
    "widgets.spinBox": "SpinBox",
    "widgets.transform_spin_box": "TransformSpinBox",
    "widgets.embeddedMenu": ["EmbeddedMenuWidget", "PersistentMenu"],
    "widgets.expandableList": "ExpandableList",
    "widgets.context_menu": ["ContextMenu", "MenuRow"],
    # A view header's show / hide / reorder menu (TableWidget / TreeWidget option).
    "widgets.column_config": "ColumnConfig",
    # Per-row color tags, a strip down a view's left edge (TableWidget / TreeWidget option).
    "widgets.row_tags": "RowTags",
    "widgets.header": "Header",
    "widgets.footer": ["Footer", "FooterStatusController", "FooterApply"],
    "widgets.formPanel": "FormPanel",
    "widgets.label": "Label",
    "widgets.lineEdit": "LineEdit",
    "widgets.mainWindow": "MainWindow",
    "widgets.menu": "Menu",
    "widgets.menuButton": "MenuButton",
    "widgets.messageBox": "MessageBox",
    "widgets.input_dialog": "InputDialog",
    "widgets.overflow_indicator": "OverflowIndicator",
    "widgets.optionBox._optionBox": [
        "OptionBox",
        "OptionBoxContainer",
    ],
    "widgets.optionBox.option_box_manager": "OptionBoxManager",
    "widgets.optionBox.options._options": ["BaseOption", "ButtonOption"],
    "widgets.optionBox.options.action": ["ActionOption", "MenuOption"],
    "widgets.optionBox.options.browse": "BrowseOption",
    "widgets.optionBox.options.clear": ["ClearOption", "ClearButton"],
    "widgets.optionBox.options.reset": "ResetOption",
    "widgets.optionBox.options.pin_values": "PinValuesOption",
    "widgets.optionBox.options.recent_values": "RecentValuesOption",
    "widgets.optionBox.options.toggle": "ToggleOption",
    "widgets.optionBox.options.disable": "DisableOption",
    "widgets.optionBox.options.value": "ValueOption",
    "widgets.optionBox.options.affix": "AffixOption",
    "widgets.optionBox.options.choice": "ChoiceOption",
    "widgets.optionBox.options.option_menu": ["OptionMenuOption", "ContextMenuOption"],
    "widgets.progressBar": "ProgressBar",
    "widgets.pushButton": "PushButton",
    "widgets.region": "Region",
    # Item-view delegates (uitk.widgets.delegates) — RowSelectionBorderDelegate
    # is the base; the capture delegates build on it and ship Bordered* variants.
    "widgets.delegates.row_selection": "RowSelectionBorderDelegate",
    "widgets.delegates.centered_icon": [
        "CenteredIconActionDelegate",
        "ICON_OPACITY_ROLE",
    ],
    "widgets.delegates.shortcut_capture": [
        "ShortcutCaptureDelegate",
        "BorderedShortcutCaptureDelegate",
    ],
    "widgets.delegates.choice_capture": [
        "ChoiceCaptureDelegate",
        "BorderedChoiceCaptureDelegate",
    ],
    # A cell's number as a bar (linear or log; a gradient track; a ghost value).
    "widgets.delegates.value_bar": "ValueBarDelegate",
    "widgets.separator": "Separator",
    "widgets.slider": "Slider",
    "widgets.tab_bar": "TabBar",
    "widgets.tableWidget": "TableWidget",
    "widgets.scriptOutput": [
        "ScriptOutput",
        "ScriptHighlighter",
        "ScriptHighlightRule",
    ],
    "widgets.textEdit": "TextEdit",
    "widgets.textEditLogHandler": "TextEditLogHandler",
    "widgets.textViewBox": "TextViewBox",
    "widgets.windowPanel": "WindowPanel",
    "widgets.form_rows": "FormRows",
    "widgets.toolBox": "ToolBox",
    "widgets.treeWidget": "TreeWidget",
    "widgets.widgetComboBox": "WidgetComboBox",
    "widgets.sequencer._sequencer": [
        "SequencerWidget",
        "ClipData",
        "TrackData",
        "RowMetrics",
        "AttributeColorDialog",
    ],
    "widgets.sequencer._editor": ["SequencerEditor", "TrackEditor"],
    "widgets.sequencer._graph_editor": ["GraphEditor"],
    "widgets.sequencer._keyframe": ["KeyframeItem"],
    # The parts a host's timeline layer builds its items from
    # (``SequencerWidget.add_layer``) -- the widget's own items are made of
    # them -- reached from a slots layer as ``self.sb.<Name>``.
    "widgets.sequencer._clip": ["ClipItem"],
    "widgets.sequencer._draggable": ["HeldGeometryMixin", "DraggableItemMixin"],
    "widgets.sequencer._drag_tooltip": ["FrameTooltip"],
    "widgets.sequencer._data": ["MenuUtils", "PatternRegistry"],
    # The transport row (play / step / range) a host panel docks on its footer
    # -- the Shot Sequencer's, reached as ``self.sb.TransportControls``.
    "widgets.sequencer._transport_controls": ["TransportControls"],
    # Widget mixins
    "widgets.mixins.attributes": "AttributesMixin",
    "widgets.mixins.convert": "ConvertMixin",
    "widgets.mixins.menu_mixin": "MenuMixin",
    "widgets.mixins.option_box_mixin": "OptionBoxMixin",
    "widgets.mixins.text": [
        "RichTextFormatter",
        "RichText",
        "TextOverlay",
    ],
    # Standalone services (uitk.managers / uitk.themes)
    "managers.background_task": "BackgroundTask",
    "managers.cancel_manager": ["CancelManager", "CancelProvider"],
    "managers.cursor_manager": ["CursorManager", "OverrideCursorGuard"],
    "managers.color_model": "ColorModel",
    "managers.field_visibility": "FieldVisibility",
    "managers.host_exit_guard": "HostExitGuard",
    "managers.macro_manager": ["MacroManagerBase", "MacroHost", "PureMacroHost"],
    "managers.offscreen_app": "OffscreenApp",
    "managers.window_height": "WindowHeight",
    "managers.window_auto_hide": "WindowAutoHide",
    "managers.icon_manager": "IconManager",
    "managers.icon_map": "IconMap",
    "managers.optional_package_manager": "OptionalPackageManager",
    "managers.panel_renames": "PanelRenames",
    "managers.preset_manager": "PresetManager",
    "managers.recent_values_store": "RecentValuesStore",
    "managers.registry_manager": ["FileRegistry", "RegistryManager"],
    "managers.settings_manager": "SettingsManager",
    "managers.shortcut_manager": "ShortcutManager",
    "managers.tool_offer": "ToolOffer",
    "managers.state_manager": "StateManager",
    "managers.reset_gesture": "ResetGesture",
    "managers.value_manager": "ValueManager",
    # A setter-kwargs row spec read without Qt (a headless run with a fresh
    # panel's values).
    "managers.widget_spec": "WidgetSpec",
    "managers.model_binding": "ModelBinding",
    # A preview panel's widgets bound over a host's scene session (Qt-free:
    # each host library's ``Preview`` binds its own session to it).
    "managers.preview_controller": ["PreviewController", "PreviewSession"],
    "themes.style_sheet": "StyleSheet",
}

# Fallbacks removed - fix imports at source
# Old fallback mappings are now in DEFAULT_INCLUDE above


def _uitk_getattr(name: str):
    """Handle special-case exports before falling back to the shared resolver."""
    if name == "examples":
        return importlib.import_module("uitk.examples")

    resolver = globals().get("_RESOLVER")
    if resolver is not None:
        try:
            return resolver.resolve(name)
        except (MovedNameError, MovedImportError):
            raise  # names its new home already
        except Exception as e:
            # Provide a clearer error for ImportErrors during resolution
            # This helps debug issues in environments like Maya's deferred evaluation
            raise AttributeError(
                f"Failed to resolve '{name}' in '{__package__}'.\n"
                f"  Check '{__package__}.__init__.py' mappings.\n"
                f"  Original Error: {e}"
            ) from e

    raise AttributeError(f"module {__package__} has no attribute '{name}'")


#: Public names that left this package (CODE_STANDARD section 5): no alias, so a
#: read raises MovedNameError naming the new home. ``{name: (new home, version)}``;
#: a move adds its names here in the same change set. A ``Class.member`` key
#: accounts for a member's move at release (``check_api_surface.py``); only
#: a root name answers at runtime.
MOVED_NAMES = {
    # A host says its event loop is native through its MarkingMenuHost (2026-10-31).
    "MarkingMenu.PRELOAD_ONLY_FROM_HOST_LOOP": (
        "uitk.MarkingMenuHost.preload_only_from_host_loop",
        "1.9.0",
    ),
    # A parameter panel, not only a DCC bridge's (2026-10-31).
    "BridgeSlotsBase": ("uitk.ParamPanelSlots", "1.9.0"),
    # A generic timeline frames a range, not a shot (2026-10-31).
    "SequencerWidget.frame_shot": ("uitk.SequencerWidget.frame_range", "1.9.0"),
    # The sequencer's shot layer -- the shot lane under the ruler and the gaps
    # between shots -- is the Shot Sequencer's, and plugs back in through
    # ``SequencerWidget.add_layer``.
    "SequencerWidget.set_shot_blocks": (
        "tentacle.slots.tools._shot_sequencer.shot_layer.ShotLayer.set_shot_blocks",
        "1.9.0",
    ),
    "SequencerWidget.selected_shot": (
        "tentacle.slots.tools._shot_sequencer.shot_layer.ShotLayer.selected_shot",
        "1.9.0",
    ),
    "SequencerWidget.clear_shot_blocks": (
        "tentacle.slots.tools._shot_sequencer.shot_layer.ShotLayer.clear_shot_blocks",
        "1.9.0",
    ),
    "SequencerWidget.add_gap_overlay": (
        "tentacle.slots.tools._shot_sequencer.shot_layer.ShotLayer.add_gap_overlay",
        "1.9.0",
    ),
    "SequencerWidget.clear_gap_overlays": (
        "tentacle.slots.tools._shot_sequencer.shot_layer.ShotLayer.clear_gap_overlays",
        "1.9.0",
    ),
    "SequencerWidget.set_all_gap_overlays_locked": (
        "tentacle.slots.tools._shot_sequencer.shot_layer.ShotLayer.set_all_gap_overlays_locked",
        "1.9.0",
    ),
    "SequencerWidget.show_gap_overlays": (
        "tentacle.slots.tools._shot_sequencer.shot_layer.ShotLayer.show_gap_overlays",
        "1.9.0",
    ),
    "RulerItem.set_shot_blocks": (
        "tentacle.slots.tools._shot_sequencer.shot_layer.ShotLayer.set_shot_blocks",
        "1.9.0",
    ),
    "RulerItem.clear_shot_blocks": (
        "tentacle.slots.tools._shot_sequencer.shot_layer.ShotLayer.clear_shot_blocks",
        "1.9.0",
    ),
    "RulerItem.selected_block": (
        "tentacle.slots.tools._shot_sequencer.shot_layer.ShotLayer.selected_shot",
        "1.9.0",
    ),
    "RulerItem.shot_block_at": (
        "tentacle.slots.tools._shot_sequencer.shot_layer.ShotLayer.shot_block_at",
        "1.9.0",
    ),
    # The Switchboard's single-use mixins became private collaborators behind the
    # class itself: every method one carried is a ``Switchboard`` method now.
    "SwitchboardSlotsMixin": ("uitk.Switchboard", "1.9.0"),
    "SwitchboardShortcutMixin": ("uitk.Switchboard", "1.9.0"),
    "SwitchboardWidgetMixin": ("uitk.Switchboard", "1.9.0"),
    "SwitchboardRulesMixin": ("uitk.Switchboard", "1.9.0"),
    "SwitchboardWidgetValuesMixin": ("uitk.Switchboard", "1.9.0"),
    "SwitchboardControlGroupsMixin": ("uitk.Switchboard", "1.9.0"),
    "SwitchboardDialogsMixin": ("uitk.Switchboard", "1.9.0"),
    "SwitchboardPlacementMixin": ("uitk.Switchboard", "1.9.0"),
    "SwitchboardEventLoopMixin": ("uitk.Switchboard", "1.9.0"),
    "SwitchboardNameMixin": ("uitk.Switchboard", "1.9.0"),
    "SwitchboardEditorsMixin": ("uitk.Switchboard", "1.9.0"),
    "SwitchboardStyleMixin": ("uitk.Switchboard", "1.9.0"),
    "SwitchboardNamespaceMixin": ("uitk.Switchboard", "1.9.0"),
    # TableWidget's single-use mixins: its header sorting is the class's own,
    # its cell formatting a private collaborator; every method is TableWidget's.
    "HeaderMixin": ("uitk.TableWidget", "1.9.0"),
    "CellFormatMixin": ("uitk.TableWidget", "1.9.0"),
    # An elision mixin nothing inherited: characters elide through
    # ``pythontk.StrUtils.truncate``, pixels through ``QFontMetrics.elidedText``.
    "TextTruncation": ("pythontk.StrUtils.truncate", "1.9.0"),
    # The pin and recent-value plugins share one popup; pins are a section of it.
    "PinnedValuesPopup": (
        "uitk.widgets.optionBox.options.recent_values.RecentValuesPopup",
        "1.10.0",
    ),
    # The pin record lives with the model both value-list options share.
    "PinnedValueEntry": (
        "uitk.managers.recent_values_store.PinnedValueEntry",
        "1.10.0",
    ),
    # Removed with no caller left (2026-12-03): the body of a constructor
    # ``preload`` option dropped in 2023. It loaded every file unregistered,
    # with no Slots; ``get_ui`` takes a list of names and adds each one.
    "Switchboard.load_all_ui": ("uitk.Switchboard.get_ui", "1.14.0"),
    # Qt overrides gone (2026-12-14): the name answers as Qt's own, the hover
    # kept live by the cursor manager (CursorManager.keep_hover_live).
    "Header.event": ("QtWidgets.QWidget.event (Qt's own)", "1.15.0"),
    "CornerSizeGrip.event": ("QtWidgets.QWidget.event (Qt's own)", "1.15.0"),
    # A drag follows the modifiers held through it (2026-11-24); aliases since then.
    "SequencerWidget.shift_held_at_press": (
        "uitk.SequencerWidget.shift_held_in_drag",
        "1.16.0",
    ),
    "SequencerWidget.ctrl_held_at_press": (
        "uitk.SequencerWidget.ctrl_held_in_drag",
        "1.16.0",
    ),
}

bootstrap_package(
    globals(),
    include=DEFAULT_INCLUDE,
    custom_getattr=_uitk_getattr,
    moved=MOVED_NAMES,
)
