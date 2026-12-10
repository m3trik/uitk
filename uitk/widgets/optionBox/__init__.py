# !/usr/bin/python
# coding=utf-8
"""The option box an input wears beside it, and the base class for new options.

- ``OptionBoxManager``: the facade, which queues options until the widget is wrapped and binds its menu.
- ``OptionBox``, ``OptionBoxContainer``: the wrapper and the container it puts the widget in.
- :mod:`.options`: the buttons, one plugin each.
"""

# Lazy-loaded via parent package - no explicit imports needed
