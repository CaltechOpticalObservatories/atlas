# Standard Library Imports
from datetime import datetime, timezone
import os

# Third-Party Library Imports
from PyQt5.QtWidgets import (QMainWindow, QAction, QActionGroup, QDockWidget,
                             QFileDialog, QDesktopWidget, QLabel, QToolBar)
from PyQt5.QtCore import Qt

from atlas.features import build_tools
from atlas.model.fits_model import SCALES
from atlas.model.saving import next_save_path
from atlas.model.zoom import ZOOM_STEP
from .frame_grid import FrameGrid

FITS_FILTER = "FITS Files (*.fits *.fit *.fts *.fits.gz *.fz);;All Files (*)"
SCALE_TITLES = {
    "linear": ("Linear", "Ctrl+3"),
    "log": ("Log", "Ctrl+4"),
}
DOCK_AREAS = {
    "left": Qt.LeftDockWidgetArea,
    "right": Qt.RightDockWidgetArea,
    "top": Qt.TopDockWidgetArea,
    "bottom": Qt.BottomDockWidgetArea,
}


class AtlasWindow(QMainWindow):
    """
    Main window for atlas.

    Only the menus and panels the configuration asks for are constructed, so a
    minimal profile really is a minimal application rather than a full one with
    things hidden.
    """

    def __init__(self, view_model, config):
        super().__init__()
        self.view_model = view_model
        self.config = config
        self.save_directory = config.save.directory

        self.setWindowTitle(config.window.title)
        screen = QDesktopWidget().screenGeometry()
        self.resize(int(screen.width() * config.window.width_fraction),
                    int(screen.height() * config.window.height_fraction))
        self.setMinimumSize(int(screen.width() * 0.3), int(screen.height() * 0.3))

        self.frame_grid = FrameGrid(view_model, self)
        self.setCentralWidget(self.frame_grid)

        self.create_menus()
        self.create_pixel_readout()
        self.statusBar().showMessage("Ready")
        self.view_model.message.connect(self.show_message)
        self.view_model.frames_changed.connect(self.update_frame_actions)
        self.view_model.current_changed.connect(self.update_frame_actions)
        self.view_model.region_changed.connect(self.update_frame_actions)

        # Tools are built last so they can append to menus that already exist.
        self.tools = build_tools(self, config.tools)
        if not self.tools_menu.actions():
            self.tools_menu.menuAction().setVisible(False)

        self.update_frame_actions()

    def closeEvent(self, event):  # pylint: disable=invalid-name
        """Qt override: stop tools' background work so the process actually exits."""
        for tool in self.tools.values():
            tool.shutdown()
        super().closeEvent(event)

    def create_menus(self):
        """Builds the menu bar."""
        menu_bar = self.menuBar()

        self.file_menu = menu_bar.addMenu("File")
        self.add_action(self.file_menu, "Open Image…", self.open_images, "Ctrl+O")
        self.add_action(self.file_menu, "Open Directory…", self.open_directory)
        self.file_menu.addSeparator()
        self.save_action = self.add_action(
            self.file_menu, "Save Frame", self.save_current_frame, "Ctrl+S")
        self.add_action(self.file_menu, "Set Save Directory…", self.choose_save_directory)
        self.file_menu.addSeparator()
        self.add_action(self.file_menu, "Quit", self.close, "Ctrl+Q")

        self.frame_menu = menu_bar.addMenu("Frame")
        self.next_action = self.add_action(
            self.frame_menu, "Next Frame", self.view_model.next_frame, "Ctrl+]")
        self.previous_action = self.add_action(
            self.frame_menu, "Previous Frame", self.view_model.previous_frame, "Ctrl+[")
        self.frame_menu.addSeparator()
        self.delete_action = self.add_action(
            self.frame_menu, "Delete Frame", self.view_model.delete_current_frame, "Ctrl+W")
        self.delete_all_action = self.add_action(
            self.frame_menu, "Delete All Frames", self.view_model.delete_all_frames)
        self.frame_menu.addSeparator()
        # Regions are drawn with Shift+drag; this is the way to remove one.
        self.clear_region_action = self.add_action(
            self.frame_menu, "Clear Region",
            lambda: self.view_model.set_region(self.view_model.current_frame, None))

        self.view_menu = menu_bar.addMenu("View")
        self.create_display_mode_actions()
        self.view_menu.addSeparator()
        self.create_scale_actions()
        self.create_zoom_actions()

        # Created up front so tools have somewhere to attach; hidden if empty.
        self.tools_menu = menu_bar.addMenu("Tools")

    def create_pixel_readout(self):
        """
        Adds the hover readout to the status bar.
        """
        self.pixel_readout = QLabel()
        font = self.pixel_readout.font()
        font.setFamily("Menlo")
        font.setStyleHint(font.Monospace)
        self.pixel_readout.setFont(font)
        # Worth copying out, like the figures in the statistics panel.
        self.pixel_readout.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.statusBar().addPermanentWidget(self.pixel_readout)

        self.frame_grid.pixel_hovered.connect(self.show_pixel)

    def show_pixel(self, readout):
        """
        Shows the pixel under the cursor, or blanks the readout when there is
        none.
        """
        if readout is None:
            self.pixel_readout.clear()
            return

        text = f"({readout.x}, {readout.y})  {readout.text}"
        if len(self.view_model.visible_frames()) > 1:
            # Tiling puts several frames under one status bar, so the numbers
            # have to say which one they came from.
            text = f"{readout.label}  {text}"
        self.pixel_readout.setText(text)

    def create_zoom_actions(self):
        """
        Adds the zoom commands, which apply to the current frame.

        Like the scale, the zoom belongs to the frame rather than the window,
        so tiled frames can be magnified independently of each other.
        """
        self.zoom_menu = self.view_menu.addMenu("Zoom")
        self.add_action(self.zoom_menu, "Zoom In",
                        lambda: self.view_model.zoom_current_by(ZOOM_STEP), "Ctrl++")
        self.add_action(self.zoom_menu, "Zoom Out",
                        lambda: self.view_model.zoom_current_by(1 / ZOOM_STEP), "Ctrl+-")
        self.zoom_menu.addSeparator()
        self.add_action(self.zoom_menu, "Zoom to Fit",
                        self.view_model.zoom_current_to_fit, "Ctrl+0")
        self.add_action(self.zoom_menu, "Actual Pixels",
                        self.frame_grid.zoom_current_to_actual, "Ctrl+9")

    def create_display_mode_actions(self):
        """Adds the single/tile display mode choice."""
        group = QActionGroup(self)
        group.setExclusive(True)

        self.mode_actions = {}
        for mode, title, shortcut in (("single", "Single Frame", "Ctrl+1"),
                                      ("tile", "Tile Frames", "Ctrl+2")):
            action = QAction(title, self)
            action.setCheckable(True)
            action.setShortcut(shortcut)
            action.setChecked(self.view_model.display_mode == mode)
            action.triggered.connect(lambda _, m=mode: self.view_model.set_display_mode(m))
            group.addAction(action)
            self.view_menu.addAction(action)
            self.mode_actions[mode] = action

        self.view_model.display_mode_changed.connect(self.sync_display_mode)

    def create_scale_actions(self):
        """Adds the intensity scale choice, which applies to the current frame."""
        self.scale_menu = self.view_menu.addMenu("Scale")
        group = QActionGroup(self)
        group.setExclusive(True)

        self.scale_actions = {}
        for scale in SCALES:
            title, shortcut = SCALE_TITLES.get(scale, (scale.capitalize(), None))
            action = QAction(title, self)
            action.setCheckable(True)
            if shortcut:
                action.setShortcut(shortcut)
            action.triggered.connect(lambda _, s=scale: self.choose_scale(s))
            group.addAction(action)
            self.scale_menu.addAction(action)
            self.scale_actions[scale] = action

    def choose_scale(self, scale):
        """
        Applies a scale to the current frame, from the menu.

        The action group has already ticked the action the user clicked, so the
        menu is re-synced afterwards: a re-render that could not happen must
        not leave a tick claiming it did.
        """
        self.view_model.set_current_scale(scale)
        self.sync_scale_actions(self.view_model.current_frame)

    def add_action(self, menu, title, slot, shortcut=None):
        """Creates a menu action wired to `slot`."""
        action = QAction(title, self)
        if shortcut:
            action.setShortcut(shortcut)
        action.triggered.connect(slot)
        menu.addAction(action)
        return action

    # What a tool adds through atlas.tool.Tool. These are the window's side of
    # the plugin API, so their behaviour is promised to plugins: change them
    # only along with atlas.api.API_VERSION.

    def add_tool_action(self, menu_name, title, slot, shortcut=None):
        """Adds a tool's entry to the named menu. See Tool.add_action."""
        menus = {"file": self.file_menu, "frame": self.frame_menu,
                 "view": self.view_menu, "tools": self.tools_menu}
        action = self.add_action(menus[menu_name], title, slot, shortcut)
        if menu_name == "tools":
            # Hidden when empty, and a tool may add to it after start up.
            self.tools_menu.menuAction().setVisible(True)
        return action

    def add_tool_dock(self, title, widget, area):
        """Adds a tool's panel and its View menu toggle. See Tool.add_dock."""
        dock = QDockWidget(title, self)
        # Named, so Qt can tell the panels apart when saving their layout.
        dock.setObjectName(f"{title} dock")
        dock.setWidget(widget)
        self.addDockWidget(DOCK_AREAS[area], dock)
        self.view_menu.addSeparator()
        self.view_menu.addAction(dock.toggleViewAction())
        return dock

    def add_tool_toolbar(self, title):
        """Adds an empty toolbar for a tool. See Tool.add_toolbar."""
        toolbar = QToolBar(title, self)
        toolbar.setObjectName(f"{title} toolbar")
        self.addToolBar(toolbar)
        return toolbar

    def open_images(self):
        """Opens one or more FITS files, each into its own frame."""
        file_names, _ = QFileDialog.getOpenFileNames(
            self, "Open FITS Image", "", FITS_FILTER)
        if not file_names:
            return

        loaded = self.view_model.load_files(file_names)
        if loaded:
            self.show_message(f"Loaded {loaded} frame{'s' if loaded != 1 else ''}.")

    def open_directory(self):
        """Opens every FITS file in a directory."""
        directory = QFileDialog.getExistingDirectory(self, "Open Directory")
        if not directory:
            return

        loaded = self.view_model.load_directory(directory)
        if loaded:
            self.show_message(f"Loaded {loaded} frame{'s' if loaded != 1 else ''}.")

    def save_current_frame(self):
        """
        Saves the current frame's raw data and header straight to
        <save directory>/<date>/<date>_<time>.fits (see atlas.model.saving),
        without asking where.
        """
        frame = self.view_model.current_frame
        if frame is None:
            return

        try:
            file_name = next_save_path(self.save_directory, datetime.now(timezone.utc))
        except OSError as error:
            self.show_message(f"Could not save: {error}")
            return

        self.view_model.save_frame(frame, file_name)

    def choose_save_directory(self):
        """Picks the directory Save Frame writes under, for this session."""
        directory = QFileDialog.getExistingDirectory(
            self, "Save Frames Under", os.path.expanduser(self.save_directory))
        if directory:
            self.save_directory = directory
            self.show_message(f"Saving frames under {directory}")

    def sync_display_mode(self, mode):
        """Keeps the View menu in step with the view model."""
        action = self.mode_actions.get(mode)
        if action is not None and not action.isChecked():
            action.setChecked(True)

    def update_frame_actions(self, *_):
        """Enables frame commands only when there is something to act on."""
        count = len(self.view_model.frames)
        for action in (self.save_action, self.delete_action, self.delete_all_action):
            action.setEnabled(count > 0)
        for action in (self.next_action, self.previous_action):
            action.setEnabled(count > 1)

        frame = self.view_model.current_frame
        self.clear_region_action.setEnabled(frame is not None and frame.region is not None)
        self.sync_scale_actions(frame)
        self.zoom_menu.setEnabled(frame is not None)

        title = self.config.window.title
        if frame is not None:
            title = f"{title} — {frame.label} ({self.view_model.current_index + 1}/{count})"
        self.setWindowTitle(title)

    def sync_scale_actions(self, frame):
        """
        Points the Scale menu at the current frame.

        The scale belongs to the frame, so with nothing loaded there is nothing
        to scale and the menu goes grey rather than claiming a setting.
        """
        self.scale_menu.setEnabled(frame is not None)
        if frame is None:
            for action in self.scale_actions.values():
                action.setChecked(False)
            return

        action = self.scale_actions.get(frame.scale)
        if action is not None and not action.isChecked():
            action.setChecked(True)

    def show_message(self, text):
        """Shows a message in the status bar."""
        self.statusBar().showMessage(text, 8000)
