# Standard Library Imports
from dataclasses import dataclass, field, fields, is_dataclass
from typing import Optional

from atlas.model.zoom import ZOOM_FIT, ZOOM_MAX, ZOOM_MIN


class ConfigError(ValueError):
    """Raised when a configuration file or command-line override is not valid."""


DISPLAY_MODES = ("single", "tile")
ZMQ_SOCKET_TYPES = ("SUB", "PULL")


@dataclass
class WindowConfig:
    """Size and titling of the main window."""
    title: str = "atlas"
    width_fraction: float = 0.8
    height_fraction: float = 0.8

    def validate(self, path):
        for name in ("width_fraction", "height_fraction"):
            value = getattr(self, name)
            if not isinstance(value, (int, float)) or not 0.1 <= value <= 1.0:
                raise ConfigError(
                    f"{path}.{name} must be a number between 0.1 and 1.0, got {value!r}")


@dataclass
class DisplayConfig:
    """How loaded frames are laid out, and how far into them they open."""
    mode: str = "single"
    tile_columns: Optional[int] = None
    # The zoom every new frame starts at, relative to fitting its tile
    zoom: float = ZOOM_FIT

    def validate(self, path):
        if self.mode not in DISPLAY_MODES:
            raise ConfigError(
                f"{path}.mode must be one of {', '.join(DISPLAY_MODES)}, got {self.mode!r}")
        if self.tile_columns is not None:
            if not isinstance(self.tile_columns, int) or self.tile_columns < 1:
                raise ConfigError(
                    f"{path}.tile_columns must be a positive integer or null, "
                    f"got {self.tile_columns!r}")
        if (isinstance(self.zoom, bool) or not isinstance(self.zoom, (int, float))
                or not ZOOM_MIN <= self.zoom <= ZOOM_MAX):
            raise ConfigError(
                f"{path}.zoom must be a number between {ZOOM_MIN} and "
                f"{ZOOM_MAX:g}, got {self.zoom!r}")


@dataclass
class TapSubtractionConfig:
    """
    Signal/reset tap subtraction for COO detector frames.

    This is instrument-specific, so it stays off unless a configuration asks
    for it; when disabled the feature is never constructed at all.
    """
    enabled: bool = False
    tap_width: int = 128
    num_taps: int = 32

    def validate(self, path):
        for name in ("tap_width", "num_taps"):
            value = getattr(self, name)
            if not isinstance(value, int) or value < 1:
                raise ConfigError(f"{path}.{name} must be a positive integer, got {value!r}")
        if self.tap_width % 2:
            raise ConfigError(
                f"{path}.tap_width must be even -- each tap splits into a signal "
                f"and a reset half, got {self.tap_width}")


@dataclass
class ZmqConfig:
    """
    Receives file names to display over ZMQ.

    Off by default: it opens a network socket, which a plain local viewing
    session has no reason to do.
    """
    enabled: bool = False
    address: str = "tcp://localhost:5555"
    socket_type: str = "SUB"
    bind: bool = False
    topic: str = ""

    def validate(self, path):
        if self.socket_type not in ZMQ_SOCKET_TYPES:
            raise ConfigError(
                f"{path}.socket_type must be one of {', '.join(ZMQ_SOCKET_TYPES)}, "
                f"got {self.socket_type!r}")
        if not isinstance(self.address, str) or "://" not in self.address:
            raise ConfigError(
                f"{path}.address must be a ZMQ endpoint such as "
                f"tcp://localhost:5555, got {self.address!r}")
        if not isinstance(self.bind, bool):
            raise ConfigError(f"{path}.bind must be true or false, got {self.bind!r}")


@dataclass
class ShmConfig:
    """
    Live-displays frames arriving on an ImageStreamIO shared-memory segment.

    Off by default: attaching to a segment assumes a running producer
    (camerad); a plain local viewing session has no reason to do that.
    """
    enabled: bool = False
    segment_name: str = "camera"
    shm_dir: str = ""
    display_fps_cap: float = 15.0
    # Share of the memory free when saving that one multi-frame save may fill
    capture_memory_fraction: float = 0.5

    def validate(self, path):
        if not isinstance(self.segment_name, str) or not self.segment_name:
            raise ConfigError(
                f"{path}.segment_name must be a non-empty string, got {self.segment_name!r}")
        if not isinstance(self.shm_dir, str):
            raise ConfigError(f"{path}.shm_dir must be a string, got {self.shm_dir!r}")
        if not isinstance(self.display_fps_cap, (int, float)) or self.display_fps_cap <= 0:
            raise ConfigError(
                f"{path}.display_fps_cap must be a positive number, got {self.display_fps_cap!r}")
        fraction = self.capture_memory_fraction
        # Not all of it: the display, the OS and everything else still need some.
        if (isinstance(fraction, bool) or not isinstance(fraction, (int, float))
                or not 0 < fraction <= 0.9):
            raise ConfigError(
                f"{path}.capture_memory_fraction must be a number above 0 and at "
                f"most 0.9, got {fraction!r}")


@dataclass
class StatisticsConfig:
    """
    A dock panel of pixel statistics for the current frame.

    Off by default, like every other panel. `update_hz` caps how often the
    figures are recomputed while a live stream is running: the median costs an
    order of magnitude more than the other statistics, so recomputing on every
    displayed frame would compete with rendering it.
    """
    enabled: bool = False
    update_hz: float = 2.0

    def validate(self, path):
        if not isinstance(self.update_hz, (int, float)) or isinstance(self.update_hz, bool):
            raise ConfigError(
                f"{path}.update_hz must be a number, got {self.update_hz!r}")
        if not 0.1 <= self.update_hz <= 60:
            raise ConfigError(
                f"{path}.update_hz must be between 0.1 and 60, got {self.update_hz!r}")


@dataclass
class SaveConfig:
    """Where File → Save Frame writes, one directory per UTC day under it."""
    directory: str = "/tmp/data"

    def validate(self, path):
        if not isinstance(self.directory, str) or not self.directory:
            raise ConfigError(
                f"{path}.directory must be a non-empty path, got {self.directory!r}")


@dataclass
class ToolsConfig:  # pylint: disable=too-many-instance-attributes
    """
    Optional tools. Everything here is opt-in so that a default launch stays a
    plain image viewer rather than accumulating panels.
    """
    header: bool = True
    histogram: bool = False
    save_button: bool = False
    tap_subtraction: TapSubtractionConfig = field(default_factory=TapSubtractionConfig)
    zmq: ZmqConfig = field(default_factory=ZmqConfig)
    shm: ShmConfig = field(default_factory=ShmConfig)
    statistics: StatisticsConfig = field(default_factory=StatisticsConfig)
    # Tools other packages add (see atlas.plugins): name -> a bool, or the
    # tool's own config section. In YAML they sit beside the built-in tools,
    # not under a `plugins` key, and are read back as attributes the same way.
    plugins: dict = field(default_factory=dict)

    def __getattr__(self, name):
        # Only reached when ordinary lookup fails, so built-in tools never get
        # here. Read through __dict__: during copying `plugins` may not be set.
        plugins = self.__dict__.get("plugins") or {}
        if name in plugins:
            return plugins[name]
        raise AttributeError(f"{type(self).__name__} has no tool {name!r}")

    def settings(self):
        """Every tool's settings, built-in first, as (name, value) pairs."""
        pairs = [(name, getattr(self, name)) for name in BUILTIN_TOOLS]
        return pairs + sorted(self.plugins.items())

    def enabled_names(self):
        """Names of the tools this configuration switches on."""
        return [name for name, value in self.settings() if getattr(value, "enabled", value)]

    def validate(self, path):
        for name in ("header", "histogram", "save_button"):
            value = getattr(self, name)
            if not isinstance(value, bool):
                raise ConfigError(f"{path}.{name} must be true or false, got {value!r}")
        self.tap_subtraction.validate(f"{path}.tap_subtraction")
        self.zmq.validate(f"{path}.zmq")
        self.shm.validate(f"{path}.shm")
        self.statistics.validate(f"{path}.statistics")
        for name, value in sorted(self.plugins.items()):
            if is_dataclass(value):
                if hasattr(value, "validate"):
                    value.validate(f"{path}.{name}")
            elif not isinstance(value, bool):
                raise ConfigError(f"{path}.{name} must be true or false, got {value!r}")


# The tools atlas itself provides, which are the keys a plugin may not take.
BUILTIN_TOOLS = tuple(f.name for f in fields(ToolsConfig) if f.name != "plugins")
RESERVED_TOOL_NAMES = frozenset(BUILTIN_TOOLS) | {"plugins"}


@dataclass
class AtlasConfig:
    """The complete resolved configuration for one atlas session."""
    window: WindowConfig = field(default_factory=WindowConfig)
    display: DisplayConfig = field(default_factory=DisplayConfig)
    save: SaveConfig = field(default_factory=SaveConfig)
    tools: ToolsConfig = field(default_factory=ToolsConfig)

    def validate(self):
        self.window.validate("window")
        self.display.validate("display")
        self.save.validate("save")
        self.tools.validate("tools")
        return self


def build(section, data, path):
    """
    Builds a config dataclass from a plain dict, rejecting unknown keys.

    Unknown keys are an error rather than being ignored: a typo in a config
    file would otherwise silently leave a feature switched off with no clue why.
    """
    if data is None:
        return section()
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must be a mapping, got {type(data).__name__}")

    known = {f.name: f for f in fields(section)}
    unknown = sorted(set(data) - set(known))
    if unknown:
        raise ConfigError(
            f"unknown key{'s' if len(unknown) > 1 else ''} in {path}: "
            f"{', '.join(unknown)} (known: {', '.join(sorted(known))})")

    values = {}
    for name, value in data.items():
        field_type = known[name].type
        if isinstance(value, bool) and is_dataclass_shorthand(field_type):
            # Allow `tap_subtraction: true` as shorthand for `{enabled: true}`.
            # This must be tried before recursing, or the bool is rejected as
            # "not a mapping".
            values[name] = field_type(enabled=value)
        elif is_dataclass(field_type):
            values[name] = build(field_type, value, f"{path}.{name}")
        else:
            values[name] = value

    return section(**values)


def is_dataclass_shorthand(field_type):
    """True for nested sections that accept a bare boolean as `enabled`."""
    return is_dataclass(field_type) and any(f.name == "enabled" for f in fields(field_type))


def build_plugin_setting(config_class, value, path):
    """
    Builds one plugin tool's setting from what the configuration gave for it.

    A tool with no config class is switched on or off by a bare boolean, like
    the built-in `header`. One with a config class takes a section, or a bare
    boolean as shorthand for its `enabled` key, like the built-in `shm`.
    Either way a tool the configuration does not mention is off.
    """
    if config_class is None:
        return False if value is None else value
    if isinstance(value, bool):
        return config_class(enabled=value)
    return build(config_class, value, path)


def build_tools(data, plugin_tools, plugin_problems, path="tools"):
    """
    Builds the tools section, accepting the installed plugins' tools as keys.

    Args:
        data (dict): The `tools` section, or None.
        plugin_tools (dict): name -> config class, or None for a tool switched
            by a bare boolean, for every plugin tool installed.
        plugin_problems (dict): name -> why it could not be loaded, for plugin
            tools that are installed but broken. Only used to explain an
            otherwise baffling "unknown key".
    """
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must be a mapping, got {type(data).__name__}")

    builtin = {name: value for name, value in data.items() if name in BUILTIN_TOOLS}
    unknown = sorted(set(data) - set(builtin) - set(plugin_tools))
    if unknown:
        known = sorted(set(BUILTIN_TOOLS) | set(plugin_tools))
        message = (f"unknown key{'s' if len(unknown) > 1 else ''} in {path}: "
                   f"{', '.join(unknown)} (known: {', '.join(known)})")
        for name in unknown:
            if name in plugin_problems:
                message += f"\n  {name} is installed but did not load: {plugin_problems[name]}"
        raise ConfigError(message)

    tools = build(ToolsConfig, builtin, path)
    for name, config_class in sorted(plugin_tools.items()):
        tools.plugins[name] = build_plugin_setting(
            config_class, data.get(name), f"{path}.{name}")
    return tools


def from_dict(data, plugin_tools=None, plugin_problems=None):
    """
    Builds and validates an AtlasConfig from a nested dict.

    Args:
        data (dict): The merged configuration.
        plugin_tools (dict): name -> config class (or None) for the plugin
            tools to accept under `tools`. None accepts only built-in tools.
        plugin_problems (dict): name -> load error, for plugin tools that are
            installed but broken.
    """
    plugin_tools = plugin_tools or {}
    plugin_problems = plugin_problems or {}
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError(f"configuration must be a mapping, got {type(data).__name__}")

    known = {f.name for f in fields(AtlasConfig)}
    unknown = sorted(set(data) - known)
    if unknown:
        raise ConfigError(
            f"unknown top-level section{'s' if len(unknown) > 1 else ''}: "
            f"{', '.join(unknown)} (known: {', '.join(sorted(known))})")

    return AtlasConfig(
        window=build(WindowConfig, data.get("window"), "window"),
        display=build(DisplayConfig, data.get("display"), "display"),
        save=build(SaveConfig, data.get("save"), "save"),
        tools=build_tools(data.get("tools"), plugin_tools, plugin_problems),
    ).validate()
