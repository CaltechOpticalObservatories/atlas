# Third-Party Library Imports
import numpy as np

from .registry import Tool, register


def extract_tap_halves(data, take_first_half, tap_width, num_taps):
    """
    Gathers one half of every tap from a tapped detector frame.

    Args:
        data (numpy.ndarray): The 2D frame to segment.
        take_first_half (bool): True for the signal half, False for the reset half.
        tap_width (int): Width of each tap segment.
        num_taps (int): Number of tap segments.

    Returns:
        numpy.ndarray: The gathered half-taps.

    Raises:
        ValueError: If the frame does not match the expected geometry.
    """
    if data.ndim != 2:
        raise ValueError(f"expected a 2D frame, got shape {data.shape}")

    height, width = data.shape
    half = tap_width // 2
    expected = tap_width * (num_taps + 1)

    if width != expected:
        raise ValueError(
            f"frame is {width} px wide but {num_taps} taps of {tap_width} px "
            f"needs {expected}")

    gathered = np.zeros((height, half * num_taps), dtype=data.dtype)
    for tap_index in range(num_taps):
        start = tap_index * tap_width
        tap = data[:, start:start + tap_width]
        part = tap[:, :half] if take_first_half else tap[:, half:]
        gathered[:, tap_index * half:(tap_index + 1) * half] = part

    return gathered


def subtract_taps(signal_data, reset_data, tap_width, num_taps):
    """
    Subtracts the signal half-taps of one frame from the reset half-taps of another.

    Returns:
        numpy.ndarray: The signed difference, in int64 so negatives survive.
    """
    signal = extract_tap_halves(signal_data, True, tap_width, num_taps)
    reset = extract_tap_halves(reset_data, False, tap_width, num_taps)

    if signal.shape != reset.shape:
        raise ValueError("signal and reset halves differ in shape")

    # The difference is genuinely signed; an unsigned accumulator would wrap
    # negatives around to full brightness.
    return reset.astype(np.int64) - signal.astype(np.int64)


@register("tap_subtraction")
class TapSubtractionTool(Tool):
    """
    Subtracts signal and reset taps of two frames into a new frame.

    This is specific to COO detector readout, which is why it stays off unless
    a configuration enables it.
    """

    def build(self):
        action = self.add_action("Subtract Signal/Reset Taps", self.subtract)
        action.setToolTip("Subtract the current frame's reset taps from the "
                          "previous frame's signal taps")

    def subtract(self):
        """Runs the subtraction on the current frame and the one before it."""
        frames = self.viewer.frames
        if len(frames) < 2:
            self.show_message(
                "Tap subtraction needs two frames; open a second image first.")
            return

        # Operate on the current frame and its predecessor, so the user picks
        # the pair with Frame -> Next/Previous.
        index = max(frames.index(self.viewer.current_frame), 1)
        signal_frame, reset_frame = frames[index - 1], frames[index]

        try:
            result = subtract_taps(
                self.viewer.image(signal_frame), self.viewer.image(reset_frame),
                self.settings.tap_width, self.settings.num_taps)
        except ValueError as error:
            self.show_message(f"Tap subtraction failed: {error}")
            return

        # The result is just another frame; it needs no special pane.
        self.viewer.add_frame(result, reset_frame.header,
                              f"{signal_frame.label} - {reset_frame.label}")
        self.show_message(f"Tap subtraction: range {result.min()} to {result.max()}")
