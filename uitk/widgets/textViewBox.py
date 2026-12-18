# !/usr/bin/python
# coding=utf-8
"""Scrollable rich-text viewer window.

Read-only counterpart to :class:`MessageBox` for content too long for
a passive popup — reports, multi-line formatted output, log dumps.
Built on :class:`WindowPanel`, so it ships with the standard uitk
chrome (themed Header / body / Footer with size grip) and integrates
with the switchboard's footer busy indicator and progress feedback.

Non-modal by design: the viewer coexists with the host application so
the user can keep working while reading. Buttons are wired to
``close()`` for the standard Accept / Reject / Destructive roles;
Apply / Reset / Help leave the window open and surface the clicked
name via :attr:`clicked_button`.

Structured data renders through :meth:`TextViewBox.format_data` --
color-coded JSON, the one place the data viewer's look is tuned.

A live preview (:meth:`TextViewBox.bind_preview`) puts option rows beside the
text and renders it again on every change: what a tool will write, seen as
its options are set, before it writes anything.
"""

import dataclasses
import html
import json
import logging
import re

from qtpy import QtCore, QtGui, QtWidgets
import pythontk as ptk

from uitk.widgets.windowPanel import WindowPanel
from uitk.widgets.mixins.text import RichTextFormatter
from uitk.widgets.mixins.shortcut_guard import ShortcutGuardMixin

_logger = logging.getLogger(__name__)


class _ViewerTextEdit(ShortcutGuardMixin, QtWidgets.QTextBrowser):
    """Read-only browser that survives host-app shortcut interception.

    QTextBrowser (not plain QTextEdit) so callers get ``setOpenExternalLinks``
    out of the box — clickable ``file://`` paths in our HTML reports route
    through ``QDesktopServices`` instead of QTextBrowser's internal
    document loader, which can't render binary textures.

    ``ShortcutGuardMixin`` (first in the MRO) is what keeps ``Ctrl+C`` working
    inside hosts like Maya that bind it application-wide; without it the user
    is left with only the context-menu Copy.
    """


class TextViewBox(WindowPanel):
    """Read-only rich-text viewer with optional standard buttons.

    Parameters mirror :class:`MessageBox` where they overlap so callers
    can swap between the two helpers without rewriting branch logic.

    Parameters
    ----------
    parent : QWidget, optional
        Anchor widget. The window reparents to ``parent.window()``.
    title : str
        Window title — shown in the header bar.
    align : str
        Default alignment when the supplied HTML lacks an ``align=``
        attribute. Default ``"left"``.
    monospace : bool
        Use a monospace body font (log / command output). Default
        ``False``.
    word_wrap : bool
        Wrap long lines. Set ``False`` for tabular content. Default
        ``True``.
    link_handler : callable, optional
        ``handler(QUrl) -> bool`` offered every clicked link first; a truthy
        return means it was handled. How an ``action://VERB?...`` link in a
        report reaches the host application -- e.g. a DCC's
        ``UiUtils.dispatch_log_link``, which selects the node a scene report
        names. Anything unhandled goes to the OS shell, except ``action://``,
        which no OS can open. Settable later as :attr:`link_handler`.
    """

    # Not a Designer widget-box entry: a standalone window, not a form element.
    designer_spec = {"visible": False}

    #: A button's canonical name (``"Ok"``, ``"Copy"`` ...) as it is clicked,
    #: before a closing role closes the window.
    button_clicked = QtCore.Signal(str)

    # Case-insensitive map from MessageBox-style button names to
    # ``(label, role, canonical_name)`` for :class:`QDialogButtonBox`.
    # Keys are lowercase so lookup is ``name.lower()``; the canonical
    # name (mixed case) is what callers see returned from
    # :attr:`clicked_button`.
    BUTTONS = {
        "ok": ("OK", QtWidgets.QDialogButtonBox.AcceptRole, "Ok"),
        "open": ("Open", QtWidgets.QDialogButtonBox.AcceptRole, "Open"),
        "save": ("Save", QtWidgets.QDialogButtonBox.AcceptRole, "Save"),
        "saveall": ("Save All", QtWidgets.QDialogButtonBox.AcceptRole, "SaveAll"),
        # A preview's verbs: each leaves it open, to export another way.
        "saveas": ("Save As…", QtWidgets.QDialogButtonBox.ApplyRole, "SaveAs"),
        "copy": ("Copy", QtWidgets.QDialogButtonBox.ApplyRole, "Copy"),
        "retry": ("Retry", QtWidgets.QDialogButtonBox.AcceptRole, "Retry"),
        "apply": ("Apply", QtWidgets.QDialogButtonBox.ApplyRole, "Apply"),
        "reset": ("Reset", QtWidgets.QDialogButtonBox.ResetRole, "Reset"),
        "restoredefaults": (
            "Restore Defaults",
            QtWidgets.QDialogButtonBox.ResetRole,
            "RestoreDefaults",
        ),
        "help": ("Help", QtWidgets.QDialogButtonBox.HelpRole, "Help"),
        "yes": ("Yes", QtWidgets.QDialogButtonBox.YesRole, "Yes"),
        "yestoall": ("Yes to All", QtWidgets.QDialogButtonBox.YesRole, "YesToAll"),
        "no": ("No", QtWidgets.QDialogButtonBox.NoRole, "No"),
        "notoall": ("No to All", QtWidgets.QDialogButtonBox.NoRole, "NoToAll"),
        "cancel": ("Cancel", QtWidgets.QDialogButtonBox.RejectRole, "Cancel"),
        "close": ("Close", QtWidgets.QDialogButtonBox.RejectRole, "Close"),
        "abort": ("Abort", QtWidgets.QDialogButtonBox.RejectRole, "Abort"),
        "ignore": ("Ignore", QtWidgets.QDialogButtonBox.RejectRole, "Ignore"),
        "discard": ("Discard", QtWidgets.QDialogButtonBox.DestructiveRole, "Discard"),
    }

    #: Token role -> CSS color for :meth:`format_data`: the one place the data
    #: viewer's color coding is tuned. Drawn from pythontk's dark-theme
    #: palettes so it reads like the rest of the ecosystem.
    DATA_COLORS = {
        "key": ptk.Palette.status()["info"][0],  # steel blue
        "string": ptk.Palette.status()["warn"][0],  # warm gold
        "number": ptk.Palette.diff()["moved"][0],  # muted purple
        "literal": ptk.Palette.status()["error"][0],  # true / false / null
        "punctuation": ptk.Palette.ui()["text_dim"].hex,
    }
    # One JSON token per match; a string followed by its colon is a key.
    _DATA_TOKEN = re.compile(
        r'(?P<string>"(?:\\.|[^"\\])*")(?P<colon>:)?'
        r"|(?P<number>-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"
        r"|(?P<literal>\btrue\b|\bfalse\b|\bnull\b)"
        r"|(?P<punctuation>[{}\[\],])"
    )

    @classmethod
    def format_data(cls, data, indent: int = 2) -> str:
        """*data* as indented, color-coded JSON HTML (one ``<pre>`` block).

        Keys, strings, numbers, ``true`` / ``false`` / ``null`` and punctuation
        each take their :attr:`DATA_COLORS` role. A value JSON cannot encode is
        shown as its ``str``, so a caller never has to pre-clean what it hands
        in.
        """
        text = json.dumps(data, indent=indent, ensure_ascii=False, default=str)

        def span(role, token):
            color = cls.DATA_COLORS[role]
            return f'<span style="color:{color}">{html.escape(token)}</span>'

        out, pos = [], 0
        for match in cls._DATA_TOKEN.finditer(text):
            out.append(html.escape(text[pos : match.start()]))  # whitespace
            if match.group("string") is not None:
                is_key = match.group("colon") is not None
                out.append(span("key" if is_key else "string", match.group("string")))
                if is_key:
                    out.append(span("punctuation", ":"))
            else:
                out.append(span(match.lastgroup, match.group()))
            pos = match.end()
        out.append(html.escape(text[pos:]))
        return f"<pre>{''.join(out)}</pre>"

    def __init__(
        self,
        parent=None,
        title: str = "",
        align: str = "left",
        monospace: bool = False,
        word_wrap: bool = True,
        link_handler=None,
    ):
        # Fullscreen: a long report reads whole on demand (also F11; Esc
        # leaves -- :meth:`keyPressEvent`). Frameless, so the OS offers none.
        super().__init__(
            title=title, header_buttons=["fullscreen", "hide"], parent=parent
        )
        self.align = align
        self._result_name = None
        self.link_handler = link_handler

        # Body: read-only QTextBrowser fills the body.
        self.text_edit = _ViewerTextEdit(self)
        self.text_edit.setReadOnly(True)
        # Force selectable + link-accessible so Ctrl+C has something to
        # copy and ``file://`` paths in HTML are clickable / focusable
        # via keyboard. Read-only QTextEdit/QTextBrowser defaults to
        # ``NoTextInteraction`` under some styles in Maya.
        self.text_edit.setTextInteractionFlags(
            QtCore.Qt.TextSelectableByMouse
            | QtCore.Qt.TextSelectableByKeyboard
            | QtCore.Qt.LinksAccessibleByMouse
            | QtCore.Qt.LinksAccessibleByKeyboard
        )
        # Disable QTextBrowser's internal navigation entirely — when no
        # ``source`` document is set, QTextBrowser may try to load the
        # clicked URL as the new document and clobber the report. Route
        # link clicks through ``QDesktopServices`` explicitly so the
        # host OS picks the right handler (image viewer for textures,
        # Explorer for folders, etc.).
        self.text_edit.setOpenLinks(False)
        self.text_edit.setOpenExternalLinks(False)
        self.text_edit.anchorClicked.connect(self._on_anchor_clicked)
        if monospace:
            self.text_edit.setFont(self._monospace_font())
        if not word_wrap:
            self.text_edit.setLineWrapMode(QtWidgets.QTextEdit.NoWrap)
        self.body_layout.addWidget(self.text_edit, 1)

        # Buttons live in the footer (right side) so the body is reserved
        # for the content. ``background=True`` gives the button bar a
        # normal styled background instead of footer-transparent, so the
        # buttons read as real UI affordances rather than ghosted onto
        # the footer.
        self.button_box = QtWidgets.QDialogButtonBox()
        self.button_box.setVisible(False)
        self.footer.add_widget(self.button_box, side="right", background=True)

        self.setProperty("class", self.__class__.__name__)

    def keyPressEvent(self, event):
        """F11 toggles fullscreen and Esc leaves it -- the header button's
        keys, the convention every browser and viewer follows. Esc outside
        fullscreen is left to the base (the window stays open)."""
        key = event.key()
        if key == QtCore.Qt.Key_F11 or (
            key == QtCore.Qt.Key_Escape and self.isFullScreen()
        ):
            self.header.toggle_fullscreen()
            event.accept()
            return
        super().keyPressEvent(event)

    def _fit_to_content(self):
        """Skip the table-aware sizing in the base class.

        ``WindowPanel._fit_to_content`` measures a contained QTableWidget.
        Viewers are TextEdit-driven and have no table to measure — the
        caller sets the size explicitly via ``resize(w, h)`` before
        showing, so ``adjustSize()`` here would clamp it down to the
        text's minimumSizeHint. Just keep whatever the caller asked
        for.
        """
        return

    @staticmethod
    def _monospace_font() -> QtGui.QFont:
        for family in ("Consolas", "Courier New", "Monospace"):
            font = QtGui.QFont(family)
            font.setStyleHint(QtGui.QFont.Monospace)
            if font.exactMatch() or family == "Monospace":
                return font
        fallback = QtGui.QFont()
        fallback.setStyleHint(QtGui.QFont.Monospace)
        return fallback

    def _on_anchor_clicked(self, url: QtCore.QUrl) -> None:
        """Offer a clicked anchor to :attr:`link_handler`, else the OS shell.

        The OS route is ``QDesktopServices``, so ``file://`` URLs hit
        Explorer / Finder / xdg-open with the system's default handler
        and the viewer's document stays intact. An ``action://`` link the
        handler did not take stops here: it names a verb of the host
        application, and handing it to the OS only raises a "no app is
        associated" dialog.
        """
        if url.isEmpty():
            return
        if self.link_handler is not None:
            try:
                if self.link_handler(url):
                    return
            except Exception:  # a failing handler must not take the viewer down
                _logger.exception(f"Link handler failed for {url.toString()}")
                return
        if url.scheme() == "action":
            return
        QtGui.QDesktopServices.openUrl(url)

    def setStandardButtons(self, *buttons) -> None:
        """Configure the visible buttons by name.

        Accepts the same name strings as :class:`MessageBox`
        (``"Ok"``, ``"Cancel"``, ``"Yes"``, ``"No"``, ...). The chosen
        name is exposed via :attr:`clicked_button` so callers can branch
        on the same strings used today with ``message_box``.

        Calling with no arguments hides the button bar entirely (useful
        for passive viewers dismissed via the window chrome).
        """
        self.button_box.clear()
        if not buttons:
            self.button_box.setVisible(False)
            return

        self.button_box.setVisible(True)
        for name in buttons:
            if not isinstance(name, str):
                continue
            spec = self.BUTTONS.get(name.lower())
            if spec is None:
                continue
            text, role, canonical = spec
            btn = self.button_box.addButton(text, role)
            # Footer buttons render with light padding at default size,
            # which makes short labels like "OK" disappear into the
            # status row. Widen each button to ~3× its natural width so
            # the controls read as deliberate affordances.
            btn.setMinimumWidth(max(btn.sizeHint().width() * 3, 90))
            btn.clicked.connect(lambda _=False, n=canonical: self._on_button_clicked(n))

    def setText(
        self,
        string: str,
        fontColor: str = "white",
        background=False,
        fontSize=None,
    ) -> None:
        """Set the body text, replacing any existing content.

        Parameters mirror :meth:`MessageBox.setText`. ``fontSize``
        defaults to ``None`` (use the widget's native size) since long
        viewer content does not benefit from MessageBox's larger
        default.
        """
        s = self._format(string, fontColor, fontSize)
        self.text_edit.setHtml(s)

        bg_css = RichTextFormatter.resolve_background(background)
        if bg_css:
            self.text_edit.setStyleSheet(f"QTextEdit {{ background-color: {bg_css}; }}")
        else:
            self.text_edit.setStyleSheet("")

    def _format(self, string: str, color: str, size) -> str:
        """*string* as the body's HTML, its links in the theme's color."""
        from uitk.themes.style_sheet import StyleSheet

        return RichTextFormatter.format(
            string,
            align=self.align,
            font_color=color,
            font_size=size,
            link_color=StyleSheet.link_color(self),
        )

    def append_text(
        self,
        string: str,
        fontColor: str = "white",
        fontSize=None,
    ) -> None:
        """Append a paragraph without clearing existing content."""
        self.text_edit.append(self._format(string, fontColor, fontSize))
        bar = self.text_edit.verticalScrollBar()
        if bar:
            bar.setValue(bar.maximum())

    def clear_text(self) -> None:
        self.text_edit.clear()

    @property
    def clicked_button(self):
        """Canonical name of the last clicked button, or ``None``.

        Read-only. Callers can connect to a button signal directly if
        they need realtime handling; this attribute is the
        click-and-look-after pattern for slot handlers.
        """
        return self._result_name

    # -- live preview -----------------------------------------------------

    def bind_preview(self, render, specs=(), values=None, on_change=None, status=None):
        """Make the viewer a live preview of *render*'s text.

        A row per spec beside the text (built by ``KindFactory``, the widget
        a spec's kind names), and every change to one renders the text again
        at once.

        Parameters:
            render: ``render(values) -> str``: the text shown, as plain text
                (never read as HTML) -- the output itself.
            specs: The options, each an ``AttributeSpec`` or a dict of its
                fields (``key``, ``label``, ``kind``, ``default``,
                ``choices``, ``tooltip``), a dict's ``hint`` its row's hint.
            values: ``{key: value}`` to start from; a spec's default else.
            on_change: ``on_change(key, value)`` once a row changed, before
                the text renders -- to keep the choice.
            status: ``status(values, text) -> str`` for the footer, asked
                right after each render; the text's line count when omitted.
        """
        from uitk.bridge.attribute_spec import AttributeSpec
        from uitk.bridge.spec import KindFactory

        self._preview_render = render
        self._preview_on_change = on_change
        self._preview_status = status
        self.preview_values = {}
        self.preview_widgets = {}
        values = values or {}
        for spec in specs:
            hint = None
            if isinstance(spec, dict):
                spec = dict(spec)
                hint = spec.pop("hint", None)
                spec = AttributeSpec(**spec)
            if spec.key in values:
                spec = dataclasses.replace(spec, default=values[spec.key])
            widget = KindFactory.make_widget(spec, self.form)
            widget.restore_state = False  # the caller keeps the values
            self.form.add(widget, label=spec.display_label, hint=hint)
            self.preview_values[spec.key] = KindFactory.read_value(widget)
            self.preview_widgets[spec.key] = widget
            KindFactory.connect_changed(
                widget, lambda value, key=spec.key: self._on_preview_row(key, value)
            )
        self._place_rows_beside_text()
        self.refresh_preview()

    @property
    def preview_text(self) -> str:
        """The text the preview shows (:meth:`bind_preview`)."""
        return getattr(self, "_preview_text", "")

    def refresh_preview(self) -> None:
        """Render the preview again -- for a change outside its rows (the data
        it shows); a no-op until :meth:`bind_preview`."""
        render = getattr(self, "_preview_render", None)
        if render is None:
            return
        text = render(dict(self.preview_values))
        self._preview_text = text
        bar = self.text_edit.verticalScrollBar()
        top = bar.value()
        self.text_edit.setPlainText(text)
        bar.setValue(top)  # an option changed, not the place being read
        status = self._preview_status
        self.footer.setText(
            status(dict(self.preview_values), text)
            if status is not None
            else f"{len(text.splitlines())} lines"
        )

    def _on_preview_row(self, key: str, value) -> None:
        """A row changed: keep its value, tell the caller, render again."""
        self.preview_values[key] = value
        if self._preview_on_change is not None:
            self._preview_on_change(key, value)
        self.refresh_preview()

    def _place_rows_beside_text(self) -> None:
        """Move the form beside the text (once): option rows read down a
        column the way a preview is compared, the text keeping the height."""
        if getattr(self, "_preview_splitter", None) is not None:
            return
        side = QtWidgets.QWidget()
        column = QtWidgets.QVBoxLayout(side)
        column.setContentsMargins(0, 0, 4, 0)
        self.body_layout.removeWidget(self.form)
        self.body_layout.removeWidget(self.text_edit)
        column.addWidget(self.form)
        column.addStretch(1)
        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal, self)
        splitter.addWidget(side)
        splitter.addWidget(self.text_edit)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setChildrenCollapsible(False)
        # The rows at their own width (a splitter starts a side at its
        # minimum, which clips a check list's labels); the text the rest.
        side_w = side.sizeHint().width()
        splitter.setSizes([side_w, max(self.width() - side_w, side_w)])
        self.body_layout.addWidget(splitter, 1)
        self._preview_splitter = splitter

    def _on_button_clicked(self, name: str) -> None:
        self._result_name = name
        self.button_clicked.emit(name)
        spec = self.BUTTONS.get(name.lower())
        if spec is None:
            return
        _, role, _canonical = spec
        # Accept / Reject / Destructive roles close the window. Apply /
        # Reset / Help leave it open; callers can read clicked_button
        # if they need to react.
        if role in (
            QtWidgets.QDialogButtonBox.AcceptRole,
            QtWidgets.QDialogButtonBox.YesRole,
            QtWidgets.QDialogButtonBox.RejectRole,
            QtWidgets.QDialogButtonBox.NoRole,
            QtWidgets.QDialogButtonBox.DestructiveRole,
        ):
            self.close()


# --------------------------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    w = TextViewBox(title="Result Viewer")
    w.resize(720, 480)
    w.setText(
        "<h2>Build Report</h2>"
        "<p>Result: success</p>"
        "<p>Warning: 3 files skipped</p>"
        "<pre>foo.py        OK\nbar.py        OK\nbaz.py        SKIP</pre>"
    )
    w.setStandardButtons("Ok", "Cancel")
    w.show()
    sys.exit(app.exec_())
