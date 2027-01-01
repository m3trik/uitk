# !/usr/bin/python
# coding=utf-8
"""The Macro Manager: the :class:`ShortcutEditor` over an application's macros.

The macros, their hotkeys and presets are
:class:`~uitk.managers.macro_manager.MacroManagerBase`'s; this is their window. Qt loads as
the window opens, so a class that has it still loads in a process without Qt.
"""

from typing import Any, Dict, Protocol, runtime_checkable


@runtime_checkable
class MacroEditorHost(Protocol):
    """What a macro host (:class:`~uitk.managers.macro_manager.MacroHost`) adds for the
    window, where its application has something to say. A host without it opens too."""

    def editor_options(self, owner: type, parent: Any) -> Dict[str, Any]:
        """What :meth:`ShortcutEditor.open_over_facade` takes from the application: its
        ``parent`` window (*parent* where one is given), and a ``collision_checker`` over
        the hotkeys that are not *owner*'s."""


class MacroEditorMixin:
    """``show_editor`` for a :class:`~uitk.managers.macro_manager.MacroManagerBase`."""

    #: Where the window keeps its view (a saved name).
    EDITOR_NAMESPACE = "macro_editor"

    _editor = None  # the open ShortcutEditor (built again once Qt has destroyed it)

    @classmethod
    def show_editor(cls, parent: Any = None) -> Any:
        """Open the Macro Manager, the shortcut editor over these macros.

        It lists every category, which the combobox filters; a double-click on a Shortcut
        cell captures a key. Its preset row is the store :meth:`apply_saved_macros`
        applies from, so a preset saved there is what the next launch restores.

        Parameters:
            parent: The window it belongs to; by default the one its host names, if any
                (:class:`MacroEditorHost`).

        Returns:
            The ``ShortcutEditor``, the same one while it lives.
        """
        from uitk.widgets.editors.shortcut_editor import (
            RegistrySwitchboardFacade,
            ShortcutEditor,
        )

        host, options = cls.HOST, {"parent": parent}
        if isinstance(host, MacroEditorHost):
            options = host.editor_options(cls, parent)
        cls._editor = ShortcutEditor.open_over_facade(
            lambda: RegistrySwitchboardFacade(
                groups=cls.editor_categories,
                get_entries=cls.get_editor_registry,
                apply_binding=lambda _group, method, sequence, _scope=None: (
                    cls.apply_editor_binding(method, sequence)
                ),
                settings_namespace=cls.EDITOR_NAMESPACE,
                logger_name=f"{cls.PRESET_PACKAGE}.macro_editor",
                editor_title="Macro Manager",
                editor_status_text=f"Assign hotkeys to {cls.PRESET_PACKAGE} macros.",
                ui_column_label="Category",
                ui_combo_prefix="Category:  ",
                default_show_all=True,
                preset_config={
                    "dir_name": cls.PRESET_NAME,
                    "package": cls.PRESET_PACKAGE,
                    "builtin_dir": cls.PRESETS_DIR,
                    "value_provider": cls.export_bindings,
                    "value_applier": cls.import_bindings,
                },
            ),
            existing=cls._editor,
            # One scope for every row: a column of toggles that do nothing.
            hide_columns=ShortcutEditor.COL_SCOPE,
            **options,
        )
        return cls._editor
