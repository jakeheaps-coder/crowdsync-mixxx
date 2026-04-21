"""Low-level OSC client for Spat Revolution spatial audio control.

Sends Open Sound Control messages over UDP to Spat Revolution,
controlling the position, spread, reverb, and gain of each audio
source (stem) in 3D space.

Spat Revolution OSC reference:
  /source/{n}/aed     [azimuth, elevation, distance]
  /source/{n}/spread  [0.0-1.0]
  /source/{n}/gain    [dB]
  /source/{n}/early   [0.0-1.0]  (early reflections send)
  /source/{n}/tail    [0.0-1.0]  (late reverb send)
  /source/{n}/width   [0.0-1.0]  (stereo width)
"""

from __future__ import annotations

import logging
from typing import Optional

from pythonosc import udp_client

logger = logging.getLogger(__name__)


class SpatOSC:
    """Thread-safe OSC sender for Spat Revolution.

    All methods are fire-and-forget UDP — no acknowledgment, no blocking.
    If Spat Revolution isn't running, messages silently go nowhere and
    audio plays normally through stereo.
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 9000):
        self._host = host
        self._port = port
        self._client: Optional[udp_client.SimpleUDPClient] = None
        self._enabled = True
        self._connect()

    def _connect(self) -> None:
        try:
            self._client = udp_client.SimpleUDPClient(self._host, self._port)
            logger.info(f"SpatOSC: sending to {self._host}:{self._port}")
        except Exception as e:
            logger.warning(f"SpatOSC: failed to create client: {e}")
            self._enabled = False

    def _send(self, address: str, args: list) -> None:
        if not self._enabled or self._client is None:
            return
        try:
            self._client.send_message(address, args)
        except Exception:
            pass  # UDP fire-and-forget — don't crash the DJ

    # --- Position ---

    def set_position(self, source: int, azimuth: float, elevation: float, distance: float) -> None:
        """Move a source in 3D space.

        Args:
            source: Source index (1-8 in our setup).
            azimuth: Horizontal angle in degrees. 0=front, 90=right, -90=left, 180=behind.
            elevation: Vertical angle in degrees. 0=ear level, 90=above, -90=below.
            distance: Distance from center in meters. 0=center, larger=further away.
        """
        self._send(f"/source/{source}/aed", [float(azimuth), float(elevation), float(distance)])

    def set_xyz(self, source: int, x: float, y: float, z: float) -> None:
        """Move a source using Cartesian coordinates (alternative to AED)."""
        self._send(f"/source/{source}/xyz", [float(x), float(y), float(z)])

    # --- Spatial Properties ---

    def set_spread(self, source: int, spread: float) -> None:
        """Set source spread. 0.0 = tight point source, 1.0 = fully diffuse."""
        self._send(f"/source/{source}/spread", [float(spread)])

    def set_width(self, source: int, width: float) -> None:
        """Set stereo width. 0.0 = mono, 1.0 = full stereo."""
        self._send(f"/source/{source}/width", [float(width)])

    # --- Gain ---

    def set_gain(self, source: int, gain_db: float) -> None:
        """Set source gain in dB."""
        self._send(f"/source/{source}/gain", [float(gain_db)])

    # --- Reverb ---

    def set_reverb(self, source: int, early: float, tail: float) -> None:
        """Set reverb send levels.

        Args:
            early: Early reflections send (0.0-1.0).
            tail: Late reverb send (0.0-1.0).
        """
        self._send(f"/source/{source}/early", [float(early)])
        self._send(f"/source/{source}/tail", [float(tail)])

    def set_early(self, source: int, early: float) -> None:
        self._send(f"/source/{source}/early", [float(early)])

    def set_tail(self, source: int, tail: float) -> None:
        self._send(f"/source/{source}/tail", [float(tail)])

    # --- Batch Operations ---

    def set_all_positions(self, positions: dict[int, tuple[float, float, float]]) -> None:
        """Set positions for multiple sources at once.

        Args:
            positions: {source_id: (azimuth, elevation, distance), ...}
        """
        for source, (az, el, dist) in positions.items():
            self.set_position(source, az, el, dist)

    def mute_source(self, source: int) -> None:
        self.set_gain(source, -60.0)

    def unmute_source(self, source: int) -> None:
        self.set_gain(source, 0.0)

    # --- Enable/Disable ---

    @property
    def enabled(self) -> bool:
        return self._enabled

    def disable(self) -> None:
        """Disable OSC output (graceful degradation when Spat isn't running)."""
        self._enabled = False

    def enable(self) -> None:
        self._enabled = True
        if self._client is None:
            self._connect()
