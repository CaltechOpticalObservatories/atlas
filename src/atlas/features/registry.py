from atlas import plugins
from atlas.tool import Tool  # pylint: disable=unused-import

_TOOLS = {}


def register(name):
    """Registers a tool class under the configuration key that enables it."""
    def decorator(tool_class):
        _TOOLS[name] = tool_class
        return tool_class
    return decorator


def registered_names():
    """Every tool name atlas knows how to build, built-in or from a plugin."""
    return sorted(set(_TOOLS) | set(plugins.tools()))


def tool_class_for(name):
    """The class registered for a tool name, or None."""
    return _TOOLS.get(name) or plugins.tools().get(name)


def build_tools(window, tools_config):
    """
    Builds the tools the configuration switches on.

    A disabled tool is never constructed, so it costs nothing and cannot add
    menu entries or panels. That is what keeps a default launch a plain viewer
    rather than a kitchen sink.

    Returns:
        dict: name -> constructed tool, for the tools that were enabled.
    """
    built = {}
    for name in tools_config.enabled_names():
        tool_class = tool_class_for(name)
        if tool_class is None:
            continue
        settings = getattr(tools_config, name)
        tool = tool_class(window, settings)
        tool.build()
        built[name] = tool
    return built
