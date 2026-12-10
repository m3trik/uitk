# !/usr/bin/python
# coding=utf-8
"""Handlers: what a host does differently, injected; external apps and their install.

- ``UiHandler``: the windows of the registered ``.ui`` files, found with their Slots classes by convention.
- ``EditorHandler``: the bundled editors.
- ``ExternalAppHandler``: external Python apps, registered, installed on demand and launched as subprocesses.
- ``BaseHandler``, ``HandlerEntry``: what every handler shares, and the entry each one lists.
"""
