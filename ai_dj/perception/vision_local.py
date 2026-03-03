"""Local fast crowd vision: optical flow energy detection.

Processes camera frames at 15 FPS via dense optical flow.
Outputs a rolling energy_visual score (0-100).
Resilient to strobe lights via luminance change filtering.
"""

from __future__ import annotations

import time
import numpy as np
import cv2
from collections import deque


class OpticalFlowAnalyzer:
    """Real-time crowd energy detection via dense optical flow."""

    def __init__(
        self,
        rolling_window_sec: float = 3.0,
        fps: int = 15,
        strobe_threshold: float = 0.4,
        target_width: int = 320,
    ):
        self.rolling_window = int(rolling_window_sec * fps)
        self.strobe_threshold = strobe_threshold
        self.target_width = target_width

        self._prev_gray: np.ndarray | None = None
        self._energy_history: deque[float] = deque(maxlen=self.rolling_window)
        self._prev_brightness: float = 0.0

    def process_frame(self, frame: np.ndarray) -> float:
        """Process a single camera frame. Returns energy_visual (0-100).

        Args:
            frame: BGR or RGB numpy array from camera (any resolution)

        Returns:
            Rolling average energy score (0-100).
        """
        # Downscale for performance
        h, w = frame.shape[:2]
        scale = self.target_width / w
        small = cv2.resize(frame, (self.target_width, int(h * scale)))

        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if len(small.shape) == 3 else small

        # Strobe detection: check if brightness changed drastically
        current_brightness = float(np.mean(gray)) / 255.0
        brightness_change = abs(current_brightness - self._prev_brightness)
        self._prev_brightness = current_brightness

        if self._prev_gray is None:
            self._prev_gray = gray
            return self._get_rolling_energy()

        # Skip this frame if it looks like a strobe flash
        if brightness_change > self.strobe_threshold:
            self._prev_gray = gray
            return self._get_rolling_energy()

        # Dense optical flow (Farneback)
        flow = cv2.calcOpticalFlowFarneback(
            self._prev_gray, gray,
            None,  # type: ignore
            pyr_scale=0.5,
            levels=3,
            winsize=15,
            iterations=3,
            poly_n=5,
            poly_sigma=1.2,
            flags=0,
        )

        # Compute magnitude of motion vectors
        mag, _ = cv2.cartToPolar(flow[..., 0], flow[..., 1])

        # Mean magnitude = raw energy signal
        mean_mag = float(np.mean(mag))

        # Normalize to 0-100 range (empirically: 0-10 pixel movement)
        frame_energy = min(100.0, mean_mag * 10.0)

        self._energy_history.append(frame_energy)
        self._prev_gray = gray

        return self._get_rolling_energy()

    def _get_rolling_energy(self) -> float:
        """Get the rolling average energy."""
        if not self._energy_history:
            return 0.0
        return round(float(np.mean(self._energy_history)), 1)

    def reset(self) -> None:
        """Reset state (e.g., camera change)."""
        self._prev_gray = None
        self._energy_history.clear()
        self._prev_brightness = 0.0
