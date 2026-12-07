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
| `atlas.tools` | A tool | The key that switches it on under `tools:` | A subclass of `atlas.api.Tool` |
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

A plugin imports from `atlas.api` and nowhere else in atlas. A tool is
constructed only when the configuration switches it on, and its `build()`
adds whatever menu entries and panels it needs:

```python
from dataclasses import dataclass

from PyQt5.QtWidgets import QLabel

from atlas.api import ConfigError, Region, Tool


@dataclass
class GuidingConfig:
    enabled: bool = False
    gain: float = 0.5

    def validate(self, path):
        if not 0 < self.gain <= 1:
            raise ConfigError(f"{path}.gain must be in (0, 1], got {self.gain!r}")


class GuidingTool(Tool):
    config_class = GuidingConfig
    requires_api = (1, 0)

    def build(self):
        self.label = QLabel()
        self.add_dock("Guiding", self.label)
        self.add_action("Guide on Region", self.guide, shortcut="Ctrl+G")
        self.viewer.current_changed.connect(self.refresh)

    def refresh(self, *_):
        frame = self.viewer.current_frame
        self.label.setText("" if frame is None else frame.label)

    def guide(self):
        frame = self.viewer.current_frame
        if frame is None or frame.region is None:
            self.show_message("Shift+drag a region on the star first.")
            return
        star = self.viewer.image(frame)[frame.region.y0:frame.region.y1,
                                        frame.region.x0:frame.region.x1]
        self.show_message(f"Guiding at gain {self.settings.gain}, peak {star.max()}")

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

## The plugin API

Everything below is exported by `atlas.api` and covered by its
[version](#versioning). Anything else in atlas, including a tool's `window`
and `view_model` attributes, is internal and can change in any release.

### `Tool`

Subclass it, and override `build()`.

| Member | What it is |
| --- | --- |
| `config_class` | A dataclass with an `enabled` field, or `None` for an on/off tool |
| `requires_api` | The `(major, minor)` API version the tool was written against |
| `settings` | The resolved configuration: a `config_class` instance, or a bool |
| `viewer` | The [`Viewer`](#viewer): the frames, and what a tool may do with them |
| `build()` | Override: add menu entries and panels. Called once, at start up |
| `shutdown()` | Override if needed: stop threads and close sockets as the window closes |
| `add_action(title, slot, menu="tools", shortcut=None)` | Adds a menu entry to `"file"`, `"frame"`, `"view"` or `"tools"`. Returns the `QAction` |
| `add_dock(title, widget, area="right")` | Puts a widget in a panel at `"left"`, `"right"`, `"top"` or `"bottom"`, with a View menu toggle. Returns the `QDockWidget` |
| `add_toolbar(title)` | Adds an empty toolbar. Returns the `QToolBar` |
| `show_message(text)` | Shows a short message in the status bar |

What a tool builds inside its own panels and toolbars is plain Qt and entirely
its own.

### `Viewer`

Every method must be called on the GUI thread. A tool that reads a stream on a
thread of its own hands each image over with a Qt signal first.

| Member | What it is |
| --- | --- |
| `frames` | Every frame, oldest first, as a tuple |
| `current_frame` | The frame the user is on, or `None` |
| `visible_frames()` | The frames on screen: the current one, or all of them when tiling |
| `image(frame)` | The 2D image atlas displays for a frame (a cube's first plane), for analysis |
| `add_frame(data, header=None, name="")` | Adds an array as a new, current frame. Returns it, or `None` if it cannot be shown |
| `show_live(data, header=None)` | Shows the newest image of a stream, replacing the live frame in place |
| `open_file(file_name)` | Opens a FITS file into a new, current frame |
| `set_current(frame)` | Makes a frame current |
| `set_region(frame, region)` | Sets a frame's `Region`, or clears it with `None` |
| `save_image(file_name, data, header=None)` | Writes FITS, telling the user. Returns `True` on success |
| `current_changed` | Signal: another frame became current, or the current one's image changed |
| `frames_changed` | Signal: frames were added or removed, or the layout changed |
| `region_changed` | Signal: a region was set or cleared |

A header may be an astropy `Header`, a mapping of keywords, or `None`.
Connect signals to slots that accept and ignore arguments
(`def refresh(self, *_)`) and read what they need from the properties: what
a signal carries is not part of the API.

### `Frame` and `Region`

Treat a `Frame` as read only, and change it through the `Viewer`. Its
attributes: `data` (the numpy array), `header` (an astropy `Header`), `label`,
`number`, `file_name`, `shape`, and `region`.

A `Region` is a box of data pixels, `Region(x0, y0, x1, y1)`, 0-based and
half open like numpy, so it covers exactly `data[y0:y1, x0:x1]`. It also has
`width` and `height`. The user draws one with Shift+drag.

### Also exported

`ConfigError`, for `validate()`; `API_VERSION`; `api_compatible(required)`;
and `MENUS` and `DOCK_AREAS`, the names `add_action` and `add_dock` accept.

## Versioning

`atlas.api.API_VERSION` is `(major, minor)`, and is separate from the atlas
release number:

- **Minor** goes up when something is added. A plugin written for 1.0 runs on
  1.3.
- **Major** goes up when something is changed or removed. A plugin written
  for 1.x does not run on 2.0.

Set `requires_api` on each tool to the version it was written against. If the
installed atlas cannot provide it, the tool is left out with a warning rather
than failing halfway through building its panel:

```text
atlas: warning: plugin tool 'guiding' (...) needs atlas plugin API 1.2, but this atlas provides 1.0
```

Within atlas, `tests/test_api.py` pins the exported names and signatures, so
the API cannot change by accident: a change fails that test until
`API_VERSION` and this page are updated with it.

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
- it is not a subclass of `atlas.api.Tool`, or its `config_class` is not a
  dataclass with an `enabled` field;
- its `requires_api` is newer than, or a different major version from, the
  installed atlas's API.

A profile name offered by both atlas and a plugin, or by two plugins, is
refused when asked for, and the error lists both files.
