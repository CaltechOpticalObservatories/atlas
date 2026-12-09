"""
The interface atlas promises to plugins.

A plugin imports from here and nowhere else in atlas:

    from atlas.api import ConfigError, Tool

Everything this module exports, and every member of those exports that
docs/plugins.md describes, is covered by API_VERSION. Anything else in atlas,
including a tool's `window` and `view_model`, is internal and may change in any
release.

API_VERSION is (major, minor):

* The minor number goes up when something is added. A plugin written for
  1.0 still works with 1.3.
* The major number goes up when something is changed or removed. A plugin
  written for 1.x is left out by atlas 2.x, with a warning, rather than
  failing halfway through building its panel.

A plugin says which version it was written against with Tool.requires_api.
"""

from atlas.config.schema import ConfigError
from atlas.model.frame import Frame
from atlas.model.region import Region
from atlas.tool import DOCK_AREAS, MENUS, Tool
from atlas.viewer import Viewer

API_VERSION = (1, 0)

__all__ = [
    "API_VERSION",
    "ConfigError",
    "DOCK_AREAS",
    "Frame",
    "MENUS",
    "Region",
    "Tool",
    "Viewer",
    "api_compatible",
]


def api_compatible(required, provided=API_VERSION):
    """
    True when a plugin needing API `required` can run on `provided`.

    Same major version, and at least the minor version the plugin needs.
    """
    return required[0] == provided[0] and required[1] <= provided[1]
