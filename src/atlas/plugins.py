"""
Tools and profiles that other packages add to atlas.

atlas stays generic; an instrument package adds what only it needs by
declaring entry points in its own pyproject.toml, and atlas finds them once
both are installed in the same environment:

    [project.entry-points."atlas.tools"]
    atc_guiding = "hispec.viewer.guiding:GuidingTool"

    [project.entry-points."atlas.profiles"]
    hispec = "hispec.viewer.profiles"

An `atlas.tools` entry point's name is the key that switches the tool on under
`tools:` in a configuration, and its value is a subclass of atlas.api.Tool.
An `atlas.profiles` entry point names a package whose *.yaml files become
profiles beside the bundled ones; the entry point's own name is only a label.

A plugin that cannot be loaded never stops atlas from starting: it is left out
and the reason kept, so the user is told why rather than shown a traceback.
"""

# Standard Library Imports
from dataclasses import fields, is_dataclass
import importlib.resources
from importlib.metadata import entry_points
import keyword
import os

from atlas.api import API_VERSION, Tool, api_compatible
from atlas.config.schema import RESERVED_TOOL_NAMES

TOOL_GROUP = "atlas.tools"
PROFILE_GROUP = "atlas.profiles"

# Filled on first use: discovery imports every plugin, so it happens once.
_CACHE = {}


def tools():
    """name -> Tool subclass, for every plugin tool that loaded."""
    return dict(_discover()["tools"])


def tool_configs():
    """name -> config class, or None for an on/off tool, for each plugin tool."""
    return {name: getattr(tool_class, "config_class", None)
            for name, tool_class in tools().items()}


def tool_problems():
    """name -> why it was left out, for plugin tools that did not load."""
    return dict(_discover()["tool_problems"])


def profile_dirs():
    """(source, directory) for every plugin profile package that loaded."""
    return list(_discover()["profile_dirs"])


def problems():
    """Every reason a plugin was left out, as messages ready to show."""
    found = _discover()
    return ([f"tool {name!r} {message}" for name, message in
             sorted(found["tool_problems"].items())] + list(found["profile_problems"]))


def clear_cache():
    """Forgets what was discovered, so the next call looks again."""
    _CACHE.clear()


def describe(entry_point):
    """Where an entry point comes from, for messages: `name = value (dist)`."""
    dist = getattr(entry_point, "dist", None)
    origin = f" from {dist.name}" if dist is not None else ""
    return f"{entry_point.name} = {entry_point.value}{origin}"


def _discover():
    if not _CACHE:
        found_tools, tool_problems_found = _discover_tools()
        found_dirs, profile_problems_found = _discover_profiles()
        _CACHE.update(tools=found_tools, tool_problems=tool_problems_found,
                      profile_dirs=found_dirs, profile_problems=profile_problems_found)
    return _CACHE


def _discover_tools():
    found, failed = {}, {}
    for entry_point in entry_points(group=TOOL_GROUP):
        name = entry_point.name
        if not name.isidentifier() or keyword.iskeyword(name):
            failed[name] = f"({describe(entry_point)}) is not a valid tool name"
            continue
        if name in RESERVED_TOOL_NAMES:
            failed[name] = f"({describe(entry_point)}) clashes with a built-in name"
            continue
        if name in found or name in failed:
            failed[name] = f"({describe(entry_point)}) is offered by more than one package"
            found.pop(name, None)
            continue
        try:
            tool_class = entry_point.load()
        # A plugin can fail in any way at import; none of them may stop atlas.
        except Exception as error:  # pylint: disable=broad-exception-caught
            failed[name] = f"({describe(entry_point)}) could not be imported: {error!r}"
            continue
        problem = check_tool_class(tool_class)
        if problem:
            failed[name] = f"({describe(entry_point)}) {problem}"
            continue
        found[name] = tool_class
    return found, failed


def check_tool_class(tool_class):
    """
    Why a class cannot be a plugin tool, or None if it can.

    Checked when it is loaded, so a mistake shows as a clear message at launch
    rather than as an AttributeError once the window is half built.
    """
    if not isinstance(tool_class, type) or not issubclass(tool_class, Tool):
        return f"is not a subclass of atlas.api.Tool: {tool_class!r}"

    problem = check_requires_api(tool_class.requires_api)
    if problem:
        return problem

    config_class = getattr(tool_class, "config_class", None)
    if config_class is None:
        return None
    if not isinstance(config_class, type) or not is_dataclass(config_class):
        return f"has a config_class that is not a dataclass: {config_class!r}"
    if "enabled" not in {f.name for f in fields(config_class)}:
        return "has a config_class with no `enabled` field to switch it on"
    return None


def check_requires_api(required):
    """Why a tool's requires_api rules it out on this atlas, or None if not."""
    if required is None:
        return None
    if (not isinstance(required, tuple) or len(required) != 2
            or not all(isinstance(part, int) and not isinstance(part, bool)
                       for part in required)):
        return f"has a requires_api that is not (major, minor): {required!r}"
    if not api_compatible(required):
        return (f"needs atlas plugin API {required[0]}.{required[1]}, but this "
                f"atlas provides {API_VERSION[0]}.{API_VERSION[1]}")
    return None


def _discover_profiles():
    found, failed = [], []
    for entry_point in entry_points(group=PROFILE_GROUP):
        source = describe(entry_point)
        try:
            directory = importlib.resources.files(entry_point.value)
        # As with tools, a broken plugin is reported and left out.
        except Exception as error:  # pylint: disable=broad-exception-caught
            failed.append(f"profiles {source} could not be imported: {error!r}")
            continue
        # Profiles are opened as ordinary files, so they must be on disk
        # rather than inside a zip.
        if not isinstance(directory, os.PathLike) or not os.path.isdir(directory):
            failed.append(f"profiles {source} is not a directory on disk")
            continue
        found.append((source, os.fspath(directory)))
    return found, failed
