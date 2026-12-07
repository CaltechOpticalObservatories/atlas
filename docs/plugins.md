# Plugins

atlas stays a generic viewer. Anything only one instrument needs, such as
guiding controls, overlays of its fibres or panels that talk to its daemons,
belongs in that instrument's own package. The package adds it to atlas as a
**plugin**. Once both are installed in the same environment, atlas finds the
plugin's tools and profiles by itself; nobody has to edit atlas or run a
different program.

```sh
pip install "my-instrument[atlas]"   # pulls in atlas as well
atlas --profile my_instrument
```

A plugin can add two things:

| Entry point group | Adds | Name | Value |
| --- | --- | --- | --- |
| `atlas.tools` | A tool | The key that switches it on under `tools:` | A subclass of `atlas.features.Tool` |
| `atlas.profiles` | Profiles | Only a label | A package holding `*.yaml` profiles |

## Declaring a plugin

In the instrument package's `pyproject.toml`:

```toml
[project.optional-dependencies]
# Pin the atlas release the plugin was written against by adding @<tag>
atlas = ["atlas @ git+https://github.com/CaltechOpticalObservatories/atlas.git"]

[project.entry-points."atlas.tools"]
guiding = "my_instrument.viewer.guiding:GuidingTool"

[project.entry-points."atlas.profiles"]
my_instrument = "my_instrument.viewer.profiles"
```

Entry points are read from the installed package's metadata, so reinstall
the package after changing them. An editable install (`pip install -e`) is
enough to pick up later edits to the code itself.

## Writing a tool

A tool is constructed only when the configuration switches it on, and its
`build()` adds whatever menu entries and panels it needs to the window:

```python
from dataclasses import dataclass

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QDockWidget, QLabel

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
        self.label = QLabel()
        dock = QDockWidget("Guiding", self.window)
        dock.setWidget(self.label)
        self.window.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.window.view_menu.addAction(dock.toggleViewAction())
        self.view_model.current_changed.connect(self.refresh)

    def refresh(self, *_):
        frame = self.view_model.current_frame
        self.label.setText("" if frame is None else frame.label)

    def shutdown(self):
        """Stop any threads or sockets here; called when the window closes."""
```

`self.settings` holds what the configuration resolved for the tool:

- **With a `config_class`**, it is an instance of that dataclass. The class
  must have an `enabled` field, and may have `validate(path)`, which raises
  `ConfigError` for a bad value. As with the built-in tools, unknown keys are
  rejected, and a bare `guiding: true` is shorthand for `{enabled: true}`.
- **Without one**, the tool is switched by a bare `true` or `false`, like
  `header`, and `self.settings` is that boolean.

Every plugin tool is off unless a configuration, a profile or `--enable`
switches it on, so installing a plugin never changes what a plain `atlas`
launch shows.

The tool is reachable afterwards as `window.tools["guiding"]`, the same way
as a built-in one.

:::{note}
`Tool`, `config_class` and the window's `tools_menu`, `view_menu` and
`show_message` are what plugins should rely on. The rest of the window and
view model is atlas's own internals, and may change between releases. Pin the
atlas version your plugin was written against.
:::

## Configuring a plugin tool

In YAML, a plugin's tool sits under `tools:` beside the built-in ones:

```yaml
tools:
  statistics: true
  guiding:
    enabled: true
    gain: 0.25
```

A profile shipped in the plugin's profiles package is written the same way.
It can then be launched with `atlas --profile <name>`.

## When a plugin is broken

A plugin that fails to import, or that does not meet the rules above, never
stops atlas from starting. It is left out, and atlas says why on every
launch:

```text
atlas: warning: plugin tool 'guiding' (guiding = my_instrument.viewer.guiding:GuidingTool from my-instrument) could not be imported: ModuleNotFoundError("No module named 'libby'")
```

If a configuration then asks for that tool, the "unknown key" error repeats
the reason, so the cause is not lost in scrollback.

A plugin is also left out, with a warning, when:

- its tool name clashes with a built-in tool's, or another plugin claims the
  same name. Two plugins with the same name are both left out rather than
  whichever happened to load last;
- it is not a subclass of `atlas.features.Tool`, or its `config_class` is not
  a dataclass with an `enabled` field.

A profile name offered by both atlas and a plugin, or by two plugins, is
refused when asked for, and the error lists both files.
