# coding=utf-8
"""The marking menu (a radial menu on a held key), its chord bindings and the host adapter.

- ``MarkingMenu``: the facade; its parts are internal (``_bindings``: which chord opens which menu; ``_input``,
  ``_navigation``, ``_presentation``, ``_hosting``; ``_resolver``: the pure menu resolution).
- ``MarkingMenuHost``, ``PureMarkingMenuHost``: what it needs from the application hosting it.
- ``Overlay``: the path drawn over the screen as the pointer moves.
"""
