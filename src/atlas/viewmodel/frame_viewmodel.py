# Standard Library Imports
import os

# Third-Party Library Imports
from astropy.io import fits
from PyQt5.QtCore import pyqtSignal, QObject
from PyQt5.QtGui import QPixmap

from atlas.model.fits_model import FITSModel, SCALES
from atlas.model.frame import Frame
from atlas.model.zoom import ZOOM_FIT

# FITS files are conventionally named with any of these extensions.
FITS_EXTENSIONS = ('.fits', '.fit', '.fts', '.fits.gz', '.fit.gz', '.fts.gz', '.fz')


class FrameViewModel(QObject):
    """
    Holds every loaded frame and the current display mode.

    There is deliberately no "one image" versus "two images" mode: frames are a
    list, and the display mode decides how many of them are on screen. Loading
    an image always keeps it, whatever is currently being shown.
    """

    frames_changed = pyqtSignal()
    current_changed = pyqtSignal(int)
    display_mode_changed = pyqtSignal(str)
    view_changed = pyqtSignal()
    region_changed = pyqtSignal()
    message = pyqtSignal(str)

    def __init__(self, config):
        super().__init__()
        self.config = config
        self.fits_model = FITSModel()
        self.frames = []
        self.current_index = -1
        self.display_mode = config.display.mode
        self._live_frame = None  # updated in place, see update_live_frame()

    def load_file(self, file_name):
        """
        Loads a FITS file into a new frame.

        Returns:
            Frame: the frame that was created, or None if the file could not
            be displayed.
        """
        try:
            data, header = self.fits_model.load_fits_image(file_name)
        except Exception as error:  # astropy raises a wide variety here
            self.message.emit(f"Could not read {os.path.basename(file_name)}: {error}")
            return None

        if data is None:
            self.message.emit(f"{os.path.basename(file_name)} contains no image data.")
            return None

        return self.add_frame(data, header, file_name)

    def add_frame(self, data, header=None, file_name=""):
        """
        Adds an image as a new frame and makes it current.

        Args:
            data (numpy.ndarray): The image.
            header: An astropy Header, a mapping of keywords, or None.
            file_name (str): Where it came from, which also labels it; a frame
                with none is labelled by its number.

        Returns:
            Frame: the frame that was created, or None if it cannot be shown.
        """
        if not isinstance(header, fits.Header):
            header = fits.Header(header or {})
        frame = self.new_frame(data, header, file_name)
        frame.pixmap = self.render(data, frame.scale)
        if frame.pixmap is None:
            return None

        self.frames.append(frame)
        self.current_index = len(self.frames) - 1
        self.frames_changed.emit()
        self.current_changed.emit(self.current_index)
        return frame

    def save_frame(self, frame, file_name):
        """
        Saves a frame's raw data and header to a FITS file.

        Returns:
            bool: True when the file was written.
        """
        return self.save_image(file_name, frame.data, frame.header)

    def save_image(self, file_name, data, header=None, frame_table=None):
        """
        Saves raw image data, which may be a cube of several frames, to a
        FITS file. See FITSModel.save_fits_image.

        Returns:
            bool: True when the file was written.
        """
        try:
            self.fits_model.save_fits_image(file_name, data, header, frame_table)
        except Exception as error:  # OSError, or astropy's verification errors
            self.message.emit(f"Could not save {os.path.basename(file_name)}: {error}")
            return False

        # The full path, since the user never chose it.
        self.message.emit(f"Saved {file_name}")
        return True

    def new_frame(self, data, header, file_name=""):
        """Creates a frame, opened at the zoom the configuration asks for."""
        frame = Frame(data, header, file_name)
        frame.zoom = self.config.display.zoom
        return frame

    def update_live_frame(self, data, keywords):
        """Updates the live frame in place instead of appending a new one."""
        if self._live_frame is not None and self._live_frame not in self.frames:
            self._live_frame = None  # user deleted it; treat as never created

        # Whatever scale the user chose for the live frame has to survive the
        # next arriving image, so read it before rendering.
        scale = "linear" if self._live_frame is None else self._live_frame.scale
        pixmap = self.render(data, scale)
        if pixmap is None:
            return

        header = fits.Header(keywords or {})  # header.py expects frame.header.cards

        if self._live_frame is None:
            self._live_frame = self.new_frame(data, header)
            self._live_frame.scale = scale
            self._live_frame.pixmap = pixmap
            self.frames.append(self._live_frame)
            self.current_index = len(self.frames) - 1
            self.frames_changed.emit()
            self.current_changed.emit(self.current_index)
        else:
            self._live_frame.data = data
            self._live_frame.header = header
            self._live_frame.pixmap = pixmap
            self.current_changed.emit(self.current_index)

    def load_files(self, file_names):
        """Loads several files, one frame each. Returns how many succeeded."""
        loaded = 0
        for file_name in file_names:
            if self.load_file(file_name) is not None:
                loaded += 1
        return loaded

    def load_directory(self, directory):
        """Loads every FITS file in a directory, oldest first."""
        if not directory:
            return 0

        paths = [os.path.join(directory, name) for name in os.listdir(directory)
                 if name.lower().endswith(FITS_EXTENSIONS)]
        if not paths:
            self.message.emit(f"No FITS files found in {directory}.")
            return 0

        paths.sort(key=os.path.getmtime)
        return self.load_files(paths)

    def render(self, data, scale="linear"):
        """Renders raw FITS data to a display pixmap on the given scale."""
        plane = self.select_display_plane(data)
        if plane is None:
            return None

        if plane.ndim == 3:
            # Already 8-bit colour: there is no detector range left to rescale.
            q_image = self.fits_model.convert_to_qimage(plane)
        else:
            normalized = self.fits_model.normalize_image(plane, scale)
            q_image = self.fits_model.convert_to_qimage(normalized)

        return QPixmap.fromImage(q_image)

    def set_current_scale(self, scale):
        """
        Re-renders the current frame on a different intensity scale.

        Only the pixmap changes: the raw data is untouched, so switching back
        and forth is lossless.
        """
        if scale not in SCALES:
            self.message.emit(f"Unknown intensity scale: {scale}.")
            return

        frame = self.current_frame
        if frame is None or frame.scale == scale:
            return

        pixmap = self.render(frame.data, scale)
        if pixmap is None:
            return

        frame.scale = scale
        frame.pixmap = pixmap
        self.current_changed.emit(self.current_index)

    def zoom_current_by(self, ratio):
        """Zooms the current frame in or out by a factor, about its centre."""
        frame = self.current_frame
        if frame is not None and frame.set_zoom(frame.zoom * ratio):
            self.view_changed.emit()

    def set_current_zoom(self, factor):
        """Zooms the current frame to a factor relative to fitting its tile."""
        frame = self.current_frame
        if frame is not None and frame.set_zoom(factor):
            self.view_changed.emit()

    def zoom_current_to_fit(self):
        """Puts the whole of the current frame back in its tile, centred."""
        frame = self.current_frame
        if frame is not None:
            frame.zoom = ZOOM_FIT
            frame.center = None
            self.view_changed.emit()

    def set_region(self, frame, region):
        """
        Sets a frame's region of interest, or clears it when given None.

        The region belongs to the frame like its zoom does, so it survives
        switching away and back, and each new image of a live stream.
        """
        if frame is None or frame not in self.frames or frame.region == region:
            return
        frame.region = region
        self.region_changed.emit()

    def select_display_plane(self, data):
        """
        Reduces FITS data to something displayable: a 2D array, or an
        (h, w, 3|4) uint8 array for colour data.
        """
        if data.ndim == 2:
            return data

        if data.ndim == 3:
            # A FITS cube is stored slowest-axis-first, (nplanes, h, w), not
            # (h, w, nplanes). Channel-last only applies to real colour data.
            if data.shape[-1] in (3, 4) and data.dtype.kind == 'u' and data.itemsize == 1:
                return data
            return data[0]

        self.message.emit(f"Unsupported image shape {data.shape}.")
        return None

    @property
    def current_frame(self):
        """The frame the user is currently on, or None when there are none."""
        if 0 <= self.current_index < len(self.frames):
            return self.frames[self.current_index]
        return None

    def visible_frames(self):
        """
        The frames the current display mode puts on screen: just the current
        one in single mode, all of them when tiling.
        """
        if self.display_mode == "tile":
            return list(self.frames)

        frame = self.current_frame
        return [frame] if frame is not None else []

    def set_current_index(self, index):
        """Selects a frame by position."""
        if not self.frames:
            return
        index = max(0, min(index, len(self.frames) - 1))
        if index != self.current_index:
            self.current_index = index
            self.current_changed.emit(index)

    def next_frame(self):
        """Moves to the next frame, wrapping around."""
        if self.frames:
            self.set_current_index((self.current_index + 1) % len(self.frames))

    def previous_frame(self):
        """Moves to the previous frame, wrapping around."""
        if self.frames:
            self.set_current_index((self.current_index - 1) % len(self.frames))

    def delete_current_frame(self):
        """Removes the current frame."""
        if not self.frames:
            return
        self.frames.pop(self.current_index)
        self.current_index = min(self.current_index, len(self.frames) - 1)
        self.frames_changed.emit()
        self.current_changed.emit(self.current_index)

    def delete_all_frames(self):
        """Removes every frame."""
        if not self.frames:
            return
        self.frames.clear()
        self.current_index = -1
        self.frames_changed.emit()
        self.current_changed.emit(self.current_index)

    def set_display_mode(self, mode):
        """Switches between single-frame and tiled display."""
        if mode == self.display_mode:
            return
        self.display_mode = mode
        self.display_mode_changed.emit(mode)
        self.frames_changed.emit()
