"""
What a tool may read and do with atlas's frames.

A plugin reaches atlas's frames through this rather than through the view model
itself. The view model is atlas's own to reorganise; this is the part of it
that atlas promises plugins, so it changes only with the plugin API version
(see atlas.api).
"""


class Viewer:
    """
    The frames atlas holds, and the ways a tool may change them.

    Every method must be called on the GUI thread. A tool reading a stream on
    a thread of its own hands each image over with a Qt signal first, as the
    built-in shm and zmq tools do.
    """

    def __init__(self, view_model):
        self._view_model = view_model

    # Signals. Each is a Qt signal to connect a slot to. Slots should accept
    # and ignore arguments (`def refresh(self, *_)`) and read what they need
    # from the properties below, since what a signal carries is not part of
    # the promise.

    @property
    def current_changed(self):
        """Emitted when another frame becomes current, or its image changes."""
        return self._view_model.current_changed

    @property
    def frames_changed(self):
        """Emitted when frames are added or removed, or the layout changes."""
        return self._view_model.frames_changed

    @property
    def region_changed(self):
        """Emitted when any frame's region of interest is set or cleared."""
        return self._view_model.region_changed

    # Reading

    @property
    def frames(self):
        """Every frame, oldest first, as a tuple: change them through methods."""
        return tuple(self._view_model.frames)

    @property
    def current_frame(self):
        """The frame the user is on, or None when there are none."""
        return self._view_model.current_frame

    def visible_frames(self):
        """The frames on screen: the current one, or every one when tiling."""
        return self._view_model.visible_frames()

    def image(self, frame):
        """
        The 2D image of a frame that atlas displays, for analysing.

        A cube gives its first plane; colour data comes back as it is. None,
        after telling the user, when the frame's data cannot be shown.
        """
        if frame is None or frame.data is None:
            return None
        return self._view_model.select_display_plane(frame.data)

    # Changing

    def open_file(self, file_name):
        """Opens a FITS file into a new, current frame. Returns it, or None."""
        return self._view_model.load_file(file_name)

    def add_frame(self, data, header=None, name=""):
        """
        Adds an array as a new frame and makes it current.

        Args:
            data (numpy.ndarray): The image, as atlas would read it from FITS.
            header: An astropy Header, a mapping of keywords, or None.
            name (str): The frame's label; atlas numbers it when empty.

        Returns:
            Frame: the new frame, or None when the data cannot be displayed.
        """
        return self._view_model.add_frame(data, header, name)

    def show_live(self, data, header=None):
        """
        Shows the newest image of a stream.

        The first call adds a live frame; later calls replace its image in
        place, keeping the user's zoom, scale and region, as the shm tool does.
        """
        self._view_model.update_live_frame(data, header)

    def set_current(self, frame):
        """Makes one of the frames current."""
        if frame in self._view_model.frames:
            self._view_model.set_current_index(self._view_model.frames.index(frame))

    def set_region(self, frame, region):
        """Sets a frame's region of interest (an atlas.api.Region), or clears it."""
        self._view_model.set_region(frame, region)

    def save_image(self, file_name, data, header=None):
        """Writes an image to a FITS file, telling the user. True on success."""
        return self._view_model.save_image(file_name, data, header)
