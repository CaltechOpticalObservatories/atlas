"""
Tools and profiles that other packages add through entry points.

Each test installs a throwaway package on sys.path and points atlas's entry
point lookup at it, so discovery imports real modules exactly as it would an
installed plugin, without anything having to be pip installed.
"""

# pytest injects fixtures as arguments of the same name.
# pylint: disable=redefined-outer-name

# Standard Library Imports
from importlib.metadata import EntryPoint
import sys
import textwrap

# Third-Party Library Imports
import pytest

from atlas import plugins
from atlas.config.loader import available_profiles, load_config
from atlas.config.schema import AtlasConfig, ConfigError, ToolsConfig, from_dict
from atlas.features import registered_names
from atlas.main import main, overrides_from_args, parse_args

PACKAGE = "atlas_test_plugin"

TOOLS_SOURCE = '''
from dataclasses import dataclass

from PyQt5.QtWidgets import QAction

from atlas.config.schema import ConfigError
from atlas.features import Tool


@dataclass
class GuidingConfig:
    enabled: bool = False
    gain: float = 0.5

    def validate(self, path):
        if not 0 < self.gain <= 1:
            raise ConfigError(f"{path}.gain must be in (0, 1], got {self.gain!r}")


class GuidingTool(Tool):
    config_class = GuidingConfig

    def build(self):
        self.action = QAction("Guide", self.window)
        self.window.tools_menu.addAction(self.action)


class OverlayTool(Tool):
    """Switched by a bare boolean: no config_class."""

    def build(self):
        self.built = True


class NotATool:
    pass


@dataclass
class NoEnabled:
    gain: float = 0.5


class NoEnabledTool(Tool):
    config_class = NoEnabled

    def build(self):
        pass
'''

PROFILE = """
display:
  mode: single
tools:
  header: false
  guiding:
    enabled: true
    gain: 0.25
"""


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    """
    Installs the test package, and returns a function that sets which entry
    points atlas sees: a list of (group, name, value).
    """
    package = tmp_path / PACKAGE
    (package / "profiles").mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "tools.py").write_text(textwrap.dedent(TOOLS_SOURCE))
    (package / "profiles" / "__init__.py").write_text("")
    (package / "profiles" / "guided.yaml").write_text(PROFILE)
    monkeypatch.syspath_prepend(str(tmp_path))

    def install(*points):
        found = [EntryPoint(name, value, group) for group, name, value in points]
        monkeypatch.setattr(plugins, "entry_points",
                            lambda group: [p for p in found if p.group == group])
        plugins.clear_cache()

    install(
        (plugins.TOOL_GROUP, "guiding", f"{PACKAGE}.tools:GuidingTool"),
        (plugins.TOOL_GROUP, "overlay", f"{PACKAGE}.tools:OverlayTool"),
        (plugins.PROFILE_GROUP, "test", f"{PACKAGE}.profiles"),
    )
    yield install

    plugins.clear_cache()
    for name in [name for name in sys.modules if name.startswith(PACKAGE)]:
        del sys.modules[name]


@pytest.mark.usefixtures("plugin")
def test_plugin_tools_are_registered():
    """Both entry points load, and nothing is reported broken."""
    assert {"guiding", "overlay"} <= set(registered_names())
    assert plugins.problems() == []


@pytest.mark.usefixtures("plugin")
def test_plugin_tool_is_off_unless_configured():
    """A plugin tool is opt-in, like every built-in one bar the header."""
    config = load_config()
    assert config.tools.guiding.enabled is False
    assert config.tools.overlay is False
    assert "guiding" not in config.tools.enabled_names()


@pytest.mark.usefixtures("plugin")
def test_plugin_tool_takes_its_own_section(tmp_path):
    """Options in a config file reach the tool's own config class."""
    path = tmp_path / "atlas.yaml"
    path.write_text("tools:\n  guiding:\n    enabled: true\n    gain: 0.75\n")
    config = load_config(config_path=str(path))
    assert config.tools.guiding.enabled is True
    assert config.tools.guiding.gain == 0.75
    assert "guiding" in config.tools.enabled_names()


@pytest.mark.usefixtures("plugin")
def test_plugin_tool_validates_its_section():
    """The plugin's validate() runs with the key's full path."""
    with pytest.raises(ConfigError, match=r"tools\.guiding\.gain must be"):
        load_config(overrides={"tools": {"guiding": {"gain": 5}}})


@pytest.mark.usefixtures("plugin")
def test_plugin_section_rejects_unknown_keys():
    """A typo inside a plugin's section is caught as it is for a built-in one."""
    with pytest.raises(ConfigError, match=r"unknown key in tools\.guiding: gian"):
        load_config(overrides={"tools": {"guiding": {"gian": 0.3}}})


@pytest.mark.usefixtures("plugin")
def test_on_off_plugin_tool_must_be_boolean():
    """A tool with no config class takes nothing but true or false."""
    with pytest.raises(ConfigError, match=r"tools\.overlay must be true or false"):
        load_config(overrides={"tools": {"overlay": "yes"}})


@pytest.mark.usefixtures("plugin")
def test_enable_flag_switches_plugin_tools_on():
    """--enable works for plugin tools of both kinds."""
    args = parse_args(["--enable", "guiding", "--enable", "overlay"])
    config = load_config(overrides=overrides_from_args(args))
    assert config.tools.guiding.enabled is True
    assert config.tools.overlay is True


@pytest.mark.usefixtures("plugin")
def test_unknown_tool_lists_plugin_tools_as_known():
    """The error for a typo names the plugin tools it could have meant."""
    with pytest.raises(ConfigError, match=r"unknown key in tools: guidng .*guiding"):
        load_config(overrides={"tools": {"guidng": True}})


def test_without_plugins_a_plugin_key_is_unknown():
    """from_dict alone accepts only the built-in tools."""
    with pytest.raises(ConfigError, match="unknown key in tools: guiding"):
        from_dict({"tools": {"guiding": True}})


@pytest.mark.usefixtures("plugin")
def test_plugins_is_not_a_configuration_key():
    """The internal `plugins` mapping cannot be written to from YAML."""
    with pytest.raises(ConfigError, match="unknown key in tools: plugins"):
        load_config(overrides={"tools": {"plugins": {}}})


def test_builtin_tools_still_read_as_before():
    """Built-in tools keep their attributes; a missing tool is an AttributeError."""
    config = AtlasConfig(tools=ToolsConfig(header=False))
    assert config.tools.header is False
    assert config.tools.shm.enabled is False
    with pytest.raises(AttributeError):
        _ = config.tools.guiding


@pytest.mark.usefixtures("plugin")
def test_enabled_plugin_tool_is_built(make_window):
    """An enabled plugin tool is built and can add to the window's menus."""
    config = load_config(overrides={"tools": {"guiding": True, "overlay": True}})
    window, _ = make_window(config)

    guiding = window.tools["guiding"]
    assert guiding.settings.enabled is True
    assert guiding.action in window.tools_menu.actions()
    assert window.tools["overlay"].built is True


@pytest.mark.usefixtures("plugin")
def test_disabled_plugin_tool_is_never_built(make_window):
    """A plugin tool that is off is never constructed."""
    window, _ = make_window(load_config())
    assert "guiding" not in window.tools
    assert "overlay" not in window.tools


@pytest.mark.usefixtures("plugin")
def test_plugin_profile_is_found_and_loaded():
    """A plugin's profiles sit beside the bundled ones and can enable its tools."""
    assert "guided" in available_profiles()
    assert "minimal" in available_profiles()
    config = load_config(profile="guided")
    assert config.tools.header is False
    assert config.tools.guiding.gain == 0.25


def test_profile_offered_twice_is_an_error(plugin, tmp_path):
    """A clashing name is refused rather than one copy quietly winning."""
    (tmp_path / PACKAGE / "profiles" / "minimal.yaml").write_text("{}\n")
    plugin((plugins.PROFILE_GROUP, "test", f"{PACKAGE}.profiles"))
    with pytest.raises(ConfigError, match="'minimal' is offered more than once"):
        load_config(profile="minimal")
    # The rest are unaffected.
    load_config(profile="viewer")


@pytest.mark.usefixtures("plugin")
def test_list_profiles_includes_plugin_profiles(capsys):
    """--list-profiles shows what a plugin adds."""
    assert main(["--list-profiles"]) == 0
    assert "guided" in capsys.readouterr().out.split()


@pytest.mark.parametrize("name, value, problem", [
    ("shm", "tools:GuidingTool", "clashes with a built-in name"),
    ("plugins", "tools:GuidingTool", "clashes with a built-in name"),
    ("bad-name", "tools:GuidingTool", "is not a valid tool name"),
    ("missing", "no_such_module:Tool", "could not be imported"),
    ("plain", "tools:NotATool", "is not a subclass of atlas.features.Tool"),
    ("unswitchable", "tools:NoEnabledTool", "no `enabled` field"),
])
def test_broken_plugin_tool_is_left_out(plugin, name, value, problem):
    """Each kind of broken tool is left out with a reason, and atlas carries on."""
    module, _, attribute = value.partition(":")
    full = f"{PACKAGE}.{value}" if module == "tools" else f"{module}:{attribute}"
    plugin((plugins.TOOL_GROUP, name, full))

    assert name not in plugins.tools()
    assert problem in plugins.tool_problems()[name]
    # The rest of atlas carries on as if it were not installed.
    load_config(profile="viewer")


def test_broken_plugin_is_explained_when_configured(plugin):
    """Asking for a broken tool says why it is missing, not just that it is unknown."""
    plugin((plugins.TOOL_GROUP, "missing", "no_such_module:Tool"))
    with pytest.raises(ConfigError, match="missing is installed but did not load"):
        load_config(overrides={"tools": {"missing": True}})


def test_tool_offered_twice_is_left_out(plugin):
    """Two packages claiming one name get neither, rather than whichever loads last."""
    plugin((plugins.TOOL_GROUP, "guiding", f"{PACKAGE}.tools:GuidingTool"),
           (plugins.TOOL_GROUP, "guiding", f"{PACKAGE}.tools:OverlayTool"))
    assert "guiding" not in plugins.tools()
    assert "more than one package" in plugins.tool_problems()["guiding"]


def test_broken_plugin_is_warned_about_at_launch(plugin, capsys):
    """A broken plugin is reported on stderr even when nothing asks for it."""
    plugin((plugins.TOOL_GROUP, "missing", "no_such_module:Tool"))
    assert main(["--list-profiles"]) == 0
    assert "atlas: warning: plugin tool 'missing'" in capsys.readouterr().err
