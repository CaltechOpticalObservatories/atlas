"""
The plugin API in atlas.api: what it exports, and that each part does what
docs/plugins.md says.

The surface tests below are deliberately brittle. If one fails, the plugin API
has changed: bump atlas.api.API_VERSION (minor for an addition, major for a
change or removal), update docs/plugins.md, and only then update the test.
"""

# pytest injects fixtures as arguments of the same name.
# pylint: disable=redefined-outer-name

# Standard Library Imports
from importlib.metadata import EntryPoint
import inspect
import subprocess
import sys

# Third-Party Library Imports
from astropy.io import fits
import numpy as np
import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QDockWidget, QLabel, QToolBar

from atlas import api, plugins
from atlas.config.schema import AtlasConfig, TapSubtractionConfig, ToolsConfig

PUBLIC_NAMES = {
    "API_VERSION", "ConfigError", "DOCK_AREAS", "Frame", "MENUS", "Region",
    "Tool", "Viewer", "api_compatible",
}
TOOL_MEMBERS = {
    "add_action": ["self", "title", "slot", "menu", "shortcut"],
    "add_dock": ["self", "title", "widget", "area"],
    "add_toolbar": ["self", "title"],
    "build": ["self"],
    "show_message": ["self", "text"],
    "shutdown": ["self"],
}
VIEWER_METHODS = {
    "add_frame": ["self", "data", "header", "name"],
    "image": ["self", "frame"],
    "open_file": ["self", "file_name"],
    "save_image": ["self", "file_name", "data", "header"],
    "set_current": ["self", "frame"],
    "set_region": ["self", "frame", "region"],
    "show_live": ["self", "data", "header"],
    "visible_frames": ["self"],
}
VIEWER_PROPERTIES = {"current_changed", "current_frame", "frames", "frames_changed",
                     "region_changed"}
FRAME_ATTRIBUTES = {"data", "header", "file_name", "label", "number", "region", "shape"}


def parameters(function):
    """A function's parameter names, in order."""
    return list(inspect.signature(function).parameters)


def test_api_exports_exactly_the_documented_names():
    """Adding or removing an export is an API change."""
    assert set(api.__all__) == PUBLIC_NAMES
    for name in PUBLIC_NAMES:
        assert hasattr(api, name)


def test_api_version_is_major_minor():
    """API_VERSION is a pair of ints, comparable with a plugin's requires_api."""
    major, minor = api.API_VERSION
    assert isinstance(major, int) and isinstance(minor, int)


def test_tool_surface_is_unchanged():
    """The methods a plugin calls or overrides keep their names and parameters."""
    for name, expected in TOOL_MEMBERS.items():
        assert parameters(getattr(api.Tool, name)) == expected, name
    assert api.Tool.config_class is None
    assert api.Tool.requires_api is None


def test_viewer_surface_is_unchanged():
    """Every public Viewer member is one the API promises, and vice versa."""
    public = {name for name in vars(api.Viewer) if not name.startswith("_")}
    assert public == set(VIEWER_METHODS) | VIEWER_PROPERTIES
    for name, expected in VIEWER_METHODS.items():
        assert parameters(getattr(api.Viewer, name)) == expected, name
    for name in VIEWER_PROPERTIES:
        assert isinstance(vars(api.Viewer)[name], property), name


def test_frame_has_the_documented_attributes(ramp):
    """What docs/plugins.md tells a plugin it may read from a frame."""
    frame = api.Frame(ramp, fits.Header(), "/data/ramp.fits")
    for name in FRAME_ATTRIBUTES:
        assert hasattr(frame, name), name


def test_api_imports_without_qt():
    """
    atlas.api, and plugin discovery with it, import nothing from Qt.

    Run in a fresh interpreter with PyQt5 made unimportable, since this one
    has long since imported it.
    """
    code = ("import sys; sys.modules['PyQt5'] = None; "
            "import atlas.api, atlas.plugins, atlas.config.loader")
    result = subprocess.run([sys.executable, "-c", code],
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("required, provided, compatible", [
    ((1, 0), (1, 0), True),
    ((1, 0), (1, 3), True),
    ((1, 3), (1, 0), False),
    ((2, 0), (1, 9), False),
    ((1, 0), (2, 0), False),
])
def test_api_compatibility(required, provided, compatible):
    """Same major version, and at least the minor version needed."""
    assert api.api_compatible(required, provided) is compatible


class ApiTool(api.Tool):
    """A tool built only from what atlas.api promises, as a plugin would be."""

    def __init__(self, window, settings):
        super().__init__(window, settings)
        self.label = None
        self.dock = None
        self.toolbar = None
        self.action = None
        self.seen = []

    def build(self):
        self.label = QLabel()
        self.dock = self.add_dock("Api", self.label, area="left")
        self.toolbar = self.add_toolbar("Api")
        self.action = self.add_action("Api Action", self.on_action, menu="frame",
                                      shortcut="Ctrl+Shift+G")
        self.viewer.current_changed.connect(self.on_current)

    def on_action(self):
        """Says so in the status bar."""
        self.show_message("api action")

    def on_current(self, *_):
        """Records each frame the viewer says is current."""
        self.seen.append(self.viewer.current_frame)


@pytest.fixture
def api_tool(make_window):
    """An ApiTool built into a fresh window, with no other tools."""
    window, view_model = make_window(AtlasConfig(tools=ToolsConfig(header=False)))
    tool = ApiTool(window, True)
    tool.build()
    return tool, window, view_model


def test_add_dock_adds_a_panel_with_a_view_toggle(api_tool):
    """The panel holds the widget and can be shown and hidden from View."""
    tool, window, _ = api_tool
    assert isinstance(tool.dock, QDockWidget)
    assert tool.dock.widget() is tool.label
    assert window.dockWidgetArea(tool.dock) == Qt.LeftDockWidgetArea
    assert tool.dock.toggleViewAction() in window.view_menu.actions()


def test_add_toolbar_adds_an_empty_toolbar(api_tool):
    """The toolbar belongs to the window and starts empty."""
    tool, window, _ = api_tool
    assert isinstance(tool.toolbar, QToolBar)
    assert tool.toolbar in window.findChildren(QToolBar)
    assert not tool.toolbar.actions()


def test_add_action_goes_in_the_named_menu(api_tool):
    """An action lands in the menu named, with its shortcut, and runs its slot."""
    tool, window, _ = api_tool
    assert tool.action in window.frame_menu.actions()
    assert tool.action.shortcut().toString() == "Ctrl+Shift+G"
    tool.action.trigger()
    assert window.statusBar().currentMessage() == "api action"


def test_add_action_shows_the_tools_menu(make_window):
    """The Tools menu is hidden while empty, and appears once a tool adds to it."""
    window, _ = make_window(AtlasConfig(tools=ToolsConfig(header=False)))
    assert not window.tools_menu.menuAction().isVisible()
    tool = ApiTool(window, True)
    tool.add_action("Later", lambda: None)
    assert window.tools_menu.menuAction().isVisible()


def test_bad_menu_or_area_is_refused(api_tool):
    """A typo in a menu or area name fails at once, naming the choices."""
    tool, _, _ = api_tool
    with pytest.raises(ValueError, match="menu must be one of"):
        tool.add_action("X", lambda: None, menu="edit")
    with pytest.raises(ValueError, match="area must be one of"):
        tool.add_dock("X", QLabel(), area="middle")


def test_add_frame_adds_a_current_frame(api_tool, ramp):
    """An array becomes a frame, current, and the tool hears about it."""
    tool, _, view_model = api_tool
    frame = tool.viewer.add_frame(ramp, {"OBJECT": "test"}, "made")
    assert tool.viewer.frames == (frame,)
    assert tool.viewer.current_frame is frame
    assert frame.label == "made"
    assert frame.header["OBJECT"] == "test"
    assert frame.zoom == view_model.config.display.zoom
    assert tool.seen[-1] is frame


def test_add_frame_without_a_header_or_name(api_tool, ramp):
    """A bare array still gets a header to show and a numbered label."""
    tool, _, _ = api_tool
    frame = tool.viewer.add_frame(ramp)
    assert isinstance(frame.header, fits.Header)
    assert frame.label == f"Frame {frame.number}"


def test_add_frame_refuses_undisplayable_data(api_tool):
    """A 1D array cannot be shown, so no frame is added."""
    tool, _, _ = api_tool
    assert tool.viewer.add_frame(np.arange(10)) is None
    assert tool.viewer.frames == ()


def test_frames_cannot_be_changed_through_the_tuple(api_tool, ramp):
    """The frame list is a copy, so a plugin cannot desynchronise the window."""
    tool, _, view_model = api_tool
    tool.viewer.add_frame(ramp)
    assert isinstance(tool.viewer.frames, tuple)
    assert tool.viewer.frames is not view_model.frames


def test_show_live_replaces_one_frame_in_place(api_tool, ramp):
    """Each image of a stream updates the same frame rather than adding one."""
    tool, _, _ = api_tool
    tool.viewer.show_live(ramp, {"EXPTIME": 1.0})
    live = tool.viewer.current_frame
    tool.viewer.show_live(ramp * 2)
    assert tool.viewer.frames == (live,)
    assert np.array_equal(live.data, ramp * 2)


def test_set_current_and_region(api_tool, ramp):
    """A plugin can pick the current frame and give it a region."""
    tool, _, _ = api_tool
    first = tool.viewer.add_frame(ramp, name="first")
    tool.viewer.add_frame(ramp, name="second")
    tool.viewer.set_current(first)
    assert tool.viewer.current_frame is first

    region = api.Region(1, 2, 5, 6)
    tool.viewer.set_region(first, region)
    assert first.region == region


def test_image_gives_the_displayed_plane(api_tool, ramp):
    """A cube is analysed by the plane atlas shows."""
    tool, _, _ = api_tool
    frame = tool.viewer.add_frame(np.stack([ramp, ramp * 2]))
    assert np.array_equal(tool.viewer.image(frame), ramp)
    assert tool.viewer.image(None) is None


def test_open_and_save_round_trip(api_tool, ramp, tmp_path):
    """save_image writes FITS that open_file reads back as a new frame."""
    tool, _, _ = api_tool
    path = str(tmp_path / "out.fits")
    assert tool.viewer.save_image(path, ramp, fits.Header({"OBJECT": "rt"})) is True
    frame = tool.viewer.open_file(path)
    assert np.array_equal(frame.data, ramp)
    assert frame.header["OBJECT"] == "rt"


def test_tap_subtraction_uses_the_api(make_window):
    """The built-in tool adds its result through Viewer.add_frame."""
    config = AtlasConfig(tools=ToolsConfig(
        header=False, tap_subtraction=TapSubtractionConfig(
            enabled=True, tap_width=4, num_taps=2)))
    window, _ = make_window(config)
    tool = window.tools["tap_subtraction"]
    signal = np.arange(24, dtype=np.int32).reshape(2, 12)
    tool.viewer.add_frame(signal, name="signal")
    tool.viewer.add_frame(signal + 100, name="reset")

    tool.subtract()

    result = tool.viewer.current_frame
    assert result.label == "signal - reset"
    assert len(tool.viewer.frames) == 3
    assert result.data.dtype == np.int64


@pytest.fixture
def plugin_with_api(tmp_path, monkeypatch):
    """Installs a plugin tool whose requires_api is set by the caller."""
    def install(required):
        (tmp_path / "api_plugin.py").write_text(
            "from atlas.api import Tool\n"
            "class Needs(Tool):\n"
            f"    requires_api = {required!r}\n"
            "    def build(self):\n"
            "        pass\n")
        monkeypatch.syspath_prepend(str(tmp_path))
        # Each case rewrites the module, so it must be imported afresh.
        monkeypatch.delitem(sys.modules, "api_plugin", raising=False)
        found = [EntryPoint("needs", "api_plugin:Needs", plugins.TOOL_GROUP)]
        monkeypatch.setattr(plugins, "entry_points",
                            lambda group: [p for p in found if p.group == group])
        plugins.clear_cache()
    yield install
    plugins.clear_cache()


@pytest.mark.parametrize("required, loads, problem", [
    (None, True, None),
    (api.API_VERSION, True, None),
    ((api.API_VERSION[0], api.API_VERSION[1] + 1), False, "needs atlas plugin API"),
    ((api.API_VERSION[0] + 1, 0), False, "needs atlas plugin API"),
    ("1.0", False, "not (major, minor)"),
    ((1,), False, "not (major, minor)"),
])
def test_requires_api_is_checked_at_discovery(plugin_with_api, required, loads, problem):
    """A plugin for an API this atlas cannot provide is left out, saying why."""
    plugin_with_api(required)
    assert ("needs" in plugins.tools()) is loads
    if problem:
        assert problem in plugins.tool_problems()["needs"]
