# !/usr/bin/python
# coding=utf-8
"""Tests for uitk.managers.tool_offer: a missing program, offered for download."""

import unittest
from types import SimpleNamespace
from unittest import mock

import pythontk as ptk
from conftest import QtBaseTestCase

from uitk import Switchboard
from uitk.managers import tool_offer
from uitk.managers.tool_offer import ToolOffer


class _Bar:
    """The footer's bar: what it was opened with, and how it was told it ended."""

    def __init__(self, sb, text):
        self.sb, self.text = sb, text

    def __enter__(self):
        self.sb.tasks.append(self.text)
        return self._update

    def _update(self, value=None, text=None):
        self.sb.ticks.append(value)
        return self.sb.keep_going

    def __exit__(self, failure, *_args):
        self.sb.tasks.append("failed" if failure else "done")


class _Panel:
    """A switchboard double: answers each prompt from *answers*, and keeps what
    was asked, said and shown."""

    def __init__(self, *answers, keep_going=True):
        self.answers = list(answers)
        self.asked, self.said, self.ticks, self.tasks = [], [], [], []
        self.keep_going = keep_going
        self.logger = mock.Mock()

    def confirm(self, text, yes, no, default=None):
        self.asked.append((text, yes, no, default))
        return self.answers.pop(0) == yes

    def message_box(self, text, *buttons):
        self.said.append((text, buttons))

    def progress(self, text="", busy=None):
        return _Bar(self, text)

    @staticmethod
    def progress_adapter(update):
        return lambda value, total: update(value)


def _resolver(install, found=None):
    """A resolver as pythontk's are: *found* where it looks, else what
    ``install(prompt)`` does once the prompt agrees."""

    def resolve(required=True, auto_install=False, prompt=True):
        if found or not auto_install:
            return found
        if not prompt("Tool 1.2 is not installed.\nDownload it <now>?"):
            raise FileNotFoundError("Tool was declined. Get it from https://tool.example/get.")
        return install(prompt)

    return resolve


class TestToolOffer(unittest.TestCase):
    def setUp(self):
        opened = self.opened = []
        patcher = mock.patch.object(
            tool_offer.QtGui,
            "QDesktopServices",
            SimpleNamespace(openUrl=lambda url: opened.append(url.toString())),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_program_that_is_there_asks_nothing(self):
        sb = _Panel()
        found = ToolOffer(sb, "Tool").settle(_resolver(None, found="C:/tool.exe"))
        self.assertEqual((found, sb.asked, sb.said), ("C:/tool.exe", [], []))

    def test_download_installs_it_and_the_feature_goes_on(self):
        def install(prompt):
            for done in range(0, 1001):
                prompt.progress(done, 1000)
            return "C:/tools/tool.exe"

        sb = _Panel("Download")
        self.assertEqual(ToolOffer(sb, "Tool").settle(_resolver(install)), "C:/tools/tool.exe")
        self.assertEqual(
            sb.asked,
            [("Tool 1.2 is not installed.<br>Download it &lt;now&gt;?", "Download", "Not Now", "Download")],
        )
        self.assertEqual(sb.ticks, list(range(101)), "one tick a percent, not one a chunk")
        self.assertEqual(sb.tasks, ["Downloading Tool…", "done"])
        self.assertEqual(sb.said, [("Installed Tool: <hl>C:/tools/tool.exe</hl>", ())])

    def test_not_now_ends_it(self):
        """No second box telling the person what they just declined."""
        sb = _Panel("Not Now")
        self.assertIsNone(ToolOffer(sb, "Tool").settle(_resolver(None)))
        self.assertEqual((len(sb.asked), sb.said, self.opened, sb.tasks), (1, [], [], []))

    def test_a_failed_download_says_why_and_offers_the_page(self):
        def fail(error):
            def install(prompt):
                raise error

            return _resolver(install)

        failures = {
            "worded by the resolver": (
                FileNotFoundError(
                    "Tool needs <x>: the download failed (https://cdn.example/t.zip: timed out). "
                    "Install it from https://tool.example/get. Or ask."
                ),
                "",
                "(https://cdn.example/t.zip: timed out).",
            ),
            "the download's own error": (
                RuntimeError("no route to https://cdn.example/t.zip"),
                "https://tool.example/get",
                "The download failed: no route to https://cdn.example/t.zip",
            ),
        }
        for case, (error, page, said) in failures.items():
            for answer, opened in (("Open Download Page", ["https://tool.example/get"]), ("Close", [])):
                with self.subTest(case=case, answer=answer):
                    del self.opened[:]
                    sb = _Panel("Download", answer)
                    self.assertIsNone(ToolOffer(sb, "Tool", page=page).settle(fail(error)))
                    text, yes, _no, _default = sb.asked[1]
                    self.assertTrue(text.startswith("<b>Tool is not installed</b><br>"), text)
                    self.assertTrue(text.endswith(said), text)
                    self.assertNotIn("tool.example", text, "the address is the button's")
                    self.assertEqual((yes, self.opened), ("Open Download Page", opened))
                    self.assertEqual(sb.tasks[1:], ["failed"], "the bar does not outlive it")

    def test_a_failure_no_answer_names_still_ends_the_bar_failed(self):
        """An error the offer has no words for (a bad archive) goes to the panel's
        own handler, and the footer never reads it as done."""

        def install(prompt):
            prompt.progress(10, 100)
            raise ValueError("not a zip file")

        sb = _Panel("Download")
        with self.assertRaises(ValueError):
            ToolOffer(sb, "Tool").settle(_resolver(install))
        self.assertEqual(sb.tasks[1:], ["failed"])

    def test_with_no_page_to_open_the_reason_stands_alone(self):
        def install(prompt):
            raise RuntimeError("checksum mismatch")

        sb = _Panel("Download")
        ToolOffer(sb, "Tool").settle(_resolver(install))
        self.assertEqual(len(sb.asked), 1)
        self.assertEqual(
            sb.said, [("<b>Tool is not installed</b><br>The download failed: checksum mismatch", ("Ok",))]
        )

    def test_one_nothing_can_download_offers_its_page(self):
        """A license or a system service: the resolver never asks."""

        def resolve(required=True, auto_install=False, prompt=True):
            if required:
                raise FileNotFoundError("Its license forbids it: unzip it into ~/mof/.\nDownload: https://mof.example/")
            return None

        sb = _Panel("Open Download Page")
        self.assertIsNone(ToolOffer(sb, "Flat").settle(resolve))
        self.assertEqual(
            sb.asked[0][0], "<b>Flat is not installed</b><br>Its license forbids it: unzip it into ~/mof/."
        )
        self.assertEqual(self.opened, ["https://mof.example/"])

    def test_esc_held_stops_the_download_quietly(self):
        def install(prompt):
            prompt.progress(10, 100)
            self.fail("the download went on")

        sb = _Panel("Download", keep_going=False)
        self.assertIsNone(ToolOffer(sb, "Tool").settle(_resolver(install)))
        self.assertEqual((len(sb.asked), sb.said, sb.tasks[-1]), (1, [], "done"))

    def test_a_download_of_unknown_size_ticks_by_the_megabyte(self):
        sb = _Panel("Download")
        offer = ToolOffer(sb, "Tool")
        for done in range(0, 3 << 20, 8192):
            offer.progress(done, 0)
        offer.installed()
        self.assertEqual(sb.ticks, [None] * 3)
        self.assertEqual(sb.said, [("Installed Tool.", ())])

    def test_a_settle_that_takes_its_outcomes_apart(self):
        sb = _Panel("Open Page")
        offer = ToolOffer(sb, "Tunnel")
        with mock.patch.object(ptk.ShareTunnel, "executable", return_value=None):
            provider = ptk.ShareTunnel.settle(
                "tailscale_serve", prompt=offer, refused=offer.refused, installed=offer.installed
            )
        self.assertIsNone(provider)
        self.assertIn("tailscale", sb.asked[0][0])
        self.assertNotIn("https://", sb.asked[0][0])


class TestSwitchboardToolOffer(QtBaseTestCase):
    def test_the_switchboard_makes_one_of_its_own(self):
        sb = Switchboard()
        offer = sb.tool_offer("FFmpeg", page="https://ffmpeg.example/")
        self.assertIsInstance(offer, ToolOffer)
        self.assertEqual((offer.sb, offer.name, offer.page), (sb, "FFmpeg", "https://ffmpeg.example/"))
        # A panel without a footer: the download runs, nothing is drawn.
        offer._start()
        offer.progress(1, 2)
        offer._finish()


if __name__ == "__main__":
    unittest.main()
