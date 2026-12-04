"""
The base class every tool derives from, built in or added by a plugin.

It lives apart from atlas.features, and imports nothing from Qt, so that
plugin discovery can check a class against it without importing every
built-in tool along the way. atlas.features re-exports it, which is where
tools import it from.
"""


class Tool:
    """
    Base class for an optional tool, built in or added by a plugin.

    `settings` is whatever the configuration resolved for the tool: a bool
    when `config_class` is None, otherwise an instance of `config_class`. A
    plugin tool that takes options sets `config_class` to a dataclass with an
    `enabled` field, and may give it a `validate(path)` method that raises
    atlas.config.schema.ConfigError; see atlas.plugins.
    """

    config_class = None

    def __init__(self, window, settings):
        self.window = window
        self.settings = settings
        self.view_model = window.view_model

    def build(self):
        """Adds this tool's menu entries and panels to the window."""
        raise NotImplementedError

    def shutdown(self):
        """Stops any background work. No-op unless a tool overrides it."""
