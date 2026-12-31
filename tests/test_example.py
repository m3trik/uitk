# !/usr/bin/python
# coding=utf-8
"""The example window's own actions."""

import os
import tempfile
import unittest
from unittest import mock

from conftest import QtBaseTestCase
from qtpy import QtCore

import pythontk as ptk
from uitk.examples.example import ExampleSlots


class TestOpenTheSourceFolder(QtBaseTestCase):
    """The folder of a source opens through the shared opener, which answers whether it did."""

    def setUp(self):
        super().setUp()
        self.slots = ExampleSlots.__new__(ExampleSlots)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = os.path.join(folder.name, "module.py")
        with open(self.source, "w", encoding="utf-8") as f:
            f.write("")
        self.actions = {
            "the menu": lambda: self.slots._reveal_selected_source(),
            "the log's link": lambda: self.slots._on_anchor_clicked(self._link()),
        }

    def _link(self):
        url = QtCore.QUrl("action://reveal")
        query = QtCore.QUrlQuery()
        query.addQueryItem("path", self.source)
        url.setQuery(query)
        return url

    def _said(self, action, opened):
        with (
            mock.patch.object(self.slots, "_selected_source_path", return_value=self.source, create=True),
            mock.patch.object(ptk.FileUtils, "open_explorer", return_value=opened) as opener,
            mock.patch.object(self.slots.logger, "success") as success,
        ):
            action()
        self.assertEqual([call.args[0] for call in opener.call_args_list], [os.path.dirname(self.source)])
        return success.called

    def test_it_says_so_only_where_the_folder_opened(self):
        """Both said it had, whatever the system answered."""
        for name, action in self.actions.items():
            with self.subTest(name):
                self.assertTrue(self._said(action, opened=True))
                self.assertFalse(self._said(action, opened=False))


if __name__ == "__main__":
    unittest.main()
