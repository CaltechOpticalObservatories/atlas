# Standard Library Imports
import copy
import os

# Third-Party Library Imports
import yaml

from atlas import plugins
from .schema import from_dict, ConfigError

PROFILE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "profiles")


def profile_paths():
    """
    name -> every YAML file offering that profile, bundled ones first.

    Plugins add profile directories beside the bundled one (see atlas.plugins).
    A name offered twice is kept twice here, so that asking for it can say
    where both copies are rather than quietly picking one.
    """
    directories = [("atlas", PROFILE_DIR)] + plugins.profile_dirs()
    found = {}
    for _, directory in directories:
        if not os.path.isdir(directory):
            continue
        for file_name in sorted(os.listdir(directory)):
            if file_name.endswith(".yaml"):
                name = os.path.splitext(file_name)[0]
                found.setdefault(name, []).append(os.path.join(directory, file_name))
    return found


def available_profiles():
    """Names of the profiles atlas can find, bundled or from plugins."""
    return sorted(profile_paths())


def profile_path(name):
    """Resolves a profile name to its YAML file."""
    paths = profile_paths().get(name)
    if not paths:
        raise ConfigError(
            f"unknown profile {name!r}; available: {', '.join(available_profiles()) or 'none'}")
    if len(paths) > 1:
        raise ConfigError(
            f"profile {name!r} is offered more than once, so which to use is "
            f"ambiguous: {', '.join(paths)}. Pass the one you mean with --config.")
    return paths[0]


def read_yaml(path):
    """Reads one YAML configuration file into a dict."""
    if not os.path.isfile(path):
        raise ConfigError(f"configuration file not found: {path}")

    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except yaml.YAMLError as error:
        raise ConfigError(f"could not parse {path}: {error}") from error

    if data is not None and not isinstance(data, dict):
        raise ConfigError(f"{path} must contain a mapping at the top level")

    return data or {}


def deep_merge(base, override):
    """
    Merges `override` onto `base`, recursing into nested mappings.

    Nested sections merge key by key rather than wholesale, so a config file
    that sets one tool option does not discard the rest of the section.
    """
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def load_config(config_path=None, profile=None, overrides=None):
    """
    Resolves the configuration for a session.

    Precedence, lowest first: schema defaults, the named profile, the config
    file, then command-line overrides. Tools from installed plugins are
    accepted alongside the built-in ones.

    Args:
        config_path (str): Path to a YAML configuration file, or None.
        profile (str): Name of a bundled or plugin profile, or None.
        overrides (dict): Nested dict of command-line overrides, or None.

    Returns:
        AtlasConfig: the validated configuration.
    """
    data = {}

    if profile:
        data = deep_merge(data, read_yaml(profile_path(profile)))

    if config_path:
        data = deep_merge(data, read_yaml(config_path))

    if overrides:
        data = deep_merge(data, overrides)

    return from_dict(data, plugins.tool_configs(), plugins.tool_problems())
