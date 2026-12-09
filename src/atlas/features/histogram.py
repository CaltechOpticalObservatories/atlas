from atlas.view.histogram import Histogram
from .registry import Tool, register


@register("histogram")
class HistogramTool(Tool):
    """Opens a histogram window for the frames currently on screen."""

    def __init__(self, window, settings):
        super().__init__(window, settings)
        self.dialog = None

    def build(self):
        self.add_action("Histogram…", self.show_histogram)

    def show_histogram(self):
        """Shows histograms of the visible frames' raw data."""
        frames = self.viewer.visible_frames()
        entries = []
        for frame in frames:
            plane = self.viewer.image(frame)
            if plane is not None:
                entries.append((frame.label, plane))

        if not entries:
            self.show_message("No image loaded to histogram.")
            return

        # Held on the tool: a local would be garbage-collected immediately and
        # the window would never appear.
        self.dialog = Histogram(entries, self.window)
        self.dialog.show()
        self.dialog.raise_()
