"""
The base class every tool derives from, built in or added by a plugin.

It lives apart from atlas.features, and imports nothing from Qt, so that
plugin discovery can check a class against it without importing every
built-in tool along the way. Plugins import it from atlas.api; built-in tools
from atlas.features.
"""

from atlas.viewer import Viewer

# Where add_dock may put a panel. Qt's own constants are looked up by the
# window, which keeps this module free of Qt.
DOCK_AREAS = ("left", "right", "top", "bottom")
# The menus add_action may add to, by name.
MENUS = ("file", "frame", "view", "tools")


class Tool:
    """
    Base class for an optional tool, built in or added by a plugin.

    `settings` is whatever the configuration resolved for the tool: a bool
    when `config_class` is None, otherwise an instance of `config_class`. A
    plugin tool that takes options sets `config_class` to a dataclass with an
    `enabled` field, and may give it a `validate(path)` method that raises
    atlas.api.ConfigError.

    A plugin should use only what atlas.api documents: `settings`, `viewer`,
    the add_* methods and show_message. `window` and `view_model` are atlas's
    internals, there for the built-in tools, and change without notice.
    """

    config_class = None
    # The plugin API version a plugin was written against, as (major, minor);
    # see atlas.api.API_VERSION. A plugin needing a newer API than the
    # installed atlas provides is left out with a warning, not half built.
    requires_api = None

    def __init__(self, window, settings):
        self.window = window
        self.settings = settings
        self.view_model = window.view_model
        self.viewer = Viewer(window.view_model)

    def build(self):
        """Adds this tool's menu entries and panels to the window."""
        raise NotImplementedError

    def shutdown(self):
        """Stops any background work. No-op unless a tool overrides it."""

    def add_action(self, title, slot, menu="tools", shortcut=None):
        """
        Adds an entry to one of the window's menus.

        Args:
            title (str): The entry's text.
            slot (callable): Called when it is chosen.
            menu (str): "file", "frame", "view" or "tools".
            shortcut (str): A key sequence such as "Ctrl+G", or None.

        Returns:
            QAction: the entry, to enable, check or relabel later.
        """
        if menu not in MENUS:
            raise ValueError(f"menu must be one of {', '.join(MENUS)}, got {menu!r}")
        return self.window.add_tool_action(menu, title, slot, shortcut)

    def add_dock(self, title, widget, area="right"):
        """
        Puts a widget in a panel beside the image, shown and hidden from View.

        Args:
            title (str): The panel's title, and its View menu entry.
            widget (QWidget): What the panel holds.
            area (str): "left", "right", "top" or "bottom", where it starts.

        Returns:
            QDockWidget: the panel.
        """
        if area not in DOCK_AREAS:
            raise ValueError(f"area must be one of {', '.join(DOCK_AREAS)}, got {area!r}")
        return self.window.add_tool_dock(title, widget, area)

    def add_toolbar(self, title):
        """
        Adds an empty toolbar to fill with actions and widgets.

        Returns:
            QToolBar: the toolbar.
        """
        return self.window.add_tool_toolbar(title)

    def show_message(self, text):
        """Shows a short message in the status bar."""
        self.window.show_message(text)
