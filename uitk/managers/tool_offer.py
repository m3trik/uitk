# !/usr/bin/python
# coding=utf-8
"""A program a feature runs, offered for download where it is missing.

The program twin of :class:`~uitk.managers.OptionalPackageManager`, which does
the same for a Python package. pythontk knows each program's download and where
it goes (``AppInstaller``, the managed tools folder); this is the panel's half:
one question, the download's progress, and how it ended.
"""

from __future__ import annotations

import html
import re
from typing import Any, Callable, Optional, Tuple

import pythontk as ptk
from qtpy import QtCore, QtGui

__all__ = ["ToolOffer"]


class ToolOffer:
    """Ask once, then download and install: :meth:`settle`.

    The person chooses **Download** or **Not Now**, and the feature goes on by
    itself when the program is in. A web address is never the message: it is a
    button, **Open Download Page**, shown only where nothing can be downloaded
    for them (a license, a system service) or the download failed.

    Made by ``Switchboard.tool_offer``. An instance is also what pythontk's
    resolvers take as *prompt*: called, it asks (``AppInstaller.consent``), and
    its :meth:`progress` is told how far the download is
    (``AppInstaller.progress_of``). A settle that takes its outcomes apart gets
    :meth:`refused` and :meth:`installed`::

        ptk.ShareTunnel.settle(None, prompt=offer, refused=offer.refused,
                               installed=offer.installed)
    """

    #: The buttons, as written.
    DOWNLOAD, NOT_NOW = "Download", "Not Now"
    OPEN_PAGE, CLOSE = "Open Download Page", "Close"

    _ADDRESS = re.compile(r"https?://[^\s<>\"']+")

    def __init__(self, sb, name: str, page: str = ""):
        """
        Parameters:
            sb: The panel's ``Switchboard``: its prompts, footer and log.
            name: The program, as a person knows it (``"FFmpeg"``).
            page: Where they can get it themselves, for a program whose own
                message names no address.
        """
        self.sb = sb
        self.name = name
        self.page = page
        #: The person said no, or stopped the download: nothing more to ask.
        self.declined = False
        self._task = None
        self._tick: Optional[Callable[..., bool]] = None
        self._shown = None

    def settle(self, resolve: Callable[..., Any]) -> Any:
        """What *resolve* finds, downloading it first where it is missing and
        the person agrees; None when the program is still not here, which they
        have then been told, or chose.

        **Explicit user actions only**: it shows a modal.

        Parameters:
            resolve: A pythontk resolver, taking ``required``, ``auto_install``
                and ``prompt`` (``ptk.VidUtils.resolve_ffmpeg``).
        """
        found = resolve(required=False)
        if found:
            return found
        self.declined = False
        try:
            found = resolve(required=True, auto_install=True, prompt=self)
        except ptk.OperationCancelled:
            self.declined = True
        except FileNotFoundError as error:  # worded for the person, page and all
            self.refused(str(error))
        except (RuntimeError, OSError, LookupError) as error:  # the download's own
            self._report(f"The download failed: {error}", self.page)
        except BaseException as error:  # no words for it here: the panel's own handler says it
            self._finish(type(error))
            raise
        else:
            self.installed(found)
        finally:
            self._finish()
        return found or None

    # ------------------------------------------------------- what pythontk calls
    def __call__(self, question: str) -> bool:
        """Ask the plain-text *question*; whether Download was the answer."""
        self.declined = not self.sb.confirm(
            self._html(question),
            yes=self.DOWNLOAD,
            no=self.NOT_NOW,
            default=self.DOWNLOAD,
        )
        if not self.declined:
            self._start()
        return not self.declined

    def progress(self, done: int, total: int) -> None:
        """Show how far the download is, in the footer.

        Raises:
            OperationCancelled: The person holds Esc over the panel.
        """
        if self._tick is None:
            self._start()
        percent = int(done * 100 / total) if total else None
        shown = percent if total else done >> 20
        if shown == self._shown:  # a chunk is 8 KB: a tick each would be the work
            return
        self._shown = shown
        going = (
            self._tick()
            if percent is None
            else self.sb.progress_adapter(self._tick)(percent, 100)
        )
        if going is False:
            self.declined = True
            self._finish()
            raise ptk.OperationCancelled(f"The {self.name} download was canceled.")

    def installed(self, path: Any = None) -> None:
        """Say it is in, and where (*path*, when it is one)."""
        self._finish()
        where = f": <hl>{html.escape(path)}</hl>" if isinstance(path, str) else "."
        self.sb.message_box(f"Installed {html.escape(self.name)}{where}")

    def refused(self, message: str) -> None:
        """Say why it is still missing: *message*, with the last web address it
        names as the button. Nothing after a no, which the person just said."""
        if self.declined:
            self._finish()
            self.sb.logger.info(f"{self.name} was not installed: declined.")
            return
        text, page = self._split_page(message)
        self._report(text, self.page or page)

    # ---------------------------------------------------------------- internal
    def _report(self, text: str, page: str) -> None:
        """Show *text* with *page* as a button, where there is one."""
        self._finish(RuntimeError)
        self.sb.logger.warning(f"{self.name} is not installed. {text} {page}".strip())
        body = f"<b>{html.escape(self.name)} is not installed</b><br>{self._html(text)}"
        if not page:
            self.sb.message_box(body, "Ok")
        elif self.sb.confirm(body, yes=self.OPEN_PAGE, no=self.CLOSE, default=self.OPEN_PAGE):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(page))

    @classmethod
    def _split_page(cls, message: str) -> Tuple[str, str]:
        """*message* up to the sentence its last web address is in, and that
        address: what a person reads, and what the button opens."""
        found = list(cls._ADDRESS.finditer(message))
        if not found:
            return message, ""
        before = message[: found[-1].start()]
        end = max(before.rfind(". ") + 1, before.rfind("\n"))
        return before[: max(end, 0)].strip(), found[-1].group().rstrip(".,;:)")

    @staticmethod
    def _html(text: str) -> str:
        return html.escape(text, quote=False).replace("\n", "<br>")

    def _start(self) -> None:
        """Open the footer's bar, once per download."""
        if self._task is None:
            self._shown = None
            self._task = self.sb.progress(text=f"Downloading {self.name}…", busy=True)
            self._tick = self._task.__enter__()

    def _finish(self, failure: Optional[type] = None) -> None:
        """Close the bar, the footer saying how the download ended."""
        if self._task is not None:
            task, self._task, self._tick = self._task, None, None
            task.__exit__(failure, None, None)
