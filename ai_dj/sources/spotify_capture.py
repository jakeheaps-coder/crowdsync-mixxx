"""Spotify audio capture via BlackHole virtual audio routing.

Captures Spotify's audio output through BlackHole channels 3-4.
Flow: Spotify plays → BlackHole captures → PCM buffer → mixing engine

Requires:
- BlackHole 16ch installed
- Spotify output routed to BlackHole (via macOS Audio MIDI Setup or Loopback)
- SpotifySource for playback control via Connect API
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Optional

import numpy as np
import sounddevice as sd

from analyzer.db import TrackRecord
from engine.buffer import TrackBuffer
from sources.spotify import SpotifySource

logger = logging.getLogger(__name__)


class SpotifyCapture:
    """Capture Spotify audio via BlackHole for mixing."""

    def __init__(
        self,
        spotify: SpotifySource,
        capture_device: Optional[int] = None,
        sr: int = 44100,
        channels: int = 2,
        buffer_size: int = 1024,
    ):
        self.spotify = spotify
        self.sr = sr
        self.channels = channels
        self.buffer_size = buffer_size

        # Find BlackHole capture device if not specified
        if capture_device is None:
            from engine.audio_router import find_blackhole
            capture_device = find_blackhole(16)
            if capture_device is None:
                logger.warning("BlackHole not found — Spotify capture will not work")

        self._capture_device = capture_device
        self._stream: Optional[sd.InputStream] = None
        self._current_buffer: Optional[TrackBuffer] = None
        self._capturing = False
        self._capture_start_time: float = 0.0

    async def capture_track(
        self,
        track: TrackRecord,
        min_seconds: float = 60.0,
        max_seconds: float = 600.0,
        spotify_device_id: Optional[str] = None,
    ) -> Optional[TrackBuffer]:
        """Capture a Spotify track's audio via BlackHole.

        1. Starts Spotify playback of the track
        2. Opens BlackHole capture stream
        3. Buffers audio until min_seconds reached
        4. Returns the buffer (capture continues in background for the rest)

        Returns None if capture failed.
        """
        if self._capture_device is None:
            logger.error("No capture device — install BlackHole 16ch")
            return None

        # Create buffer
        buffer = TrackBuffer(sr=self.sr, min_seconds=min_seconds)
        buffer.track_id = track.id
        buffer.title = track.title
        buffer.artist = track.artist
        self._current_buffer = buffer

        # Start Spotify playback
        track_uri = f"spotify:track:{track.source_id}"
        success = await self.spotify.play_track(track_uri, device_id=spotify_device_id)
        if not success:
            logger.error(f"Failed to start Spotify playback for {track.title}")
            return None

        logger.info(f"Capturing: {track.artist} - {track.title} via BlackHole")

        # Start audio capture
        self._capturing = True
        self._capture_start_time = time.time()

        self._stream = sd.InputStream(
            device=self._capture_device,
            samplerate=self.sr,
            channels=self.channels,
            dtype="float32",
            blocksize=self.buffer_size,
            callback=self._capture_callback,
        )
        self._stream.start()

        # Wait until minimum buffer is ready
        timeout = min_seconds + 10  # Extra 10s margin
        start = time.time()
        while not buffer.is_ready and time.time() - start < timeout:
            await asyncio.sleep(0.5)

        if not buffer.is_ready:
            logger.warning("Capture buffer not ready within timeout")
            self.stop_capture()
            return None

        # Continue capturing in background until track ends or max_seconds
        asyncio.create_task(self._background_capture(buffer, track, max_seconds))

        return buffer

    def _capture_callback(
        self,
        indata: np.ndarray,
        frames: int,
        time_info: dict,
        status: sd.CallbackFlags,
    ) -> None:
        """Audio capture callback — receives BlackHole audio."""
        if status:
            logger.debug(f"Capture status: {status}")

        if not self._capturing or self._current_buffer is None:
            return

        # Convert stereo to mono if needed
        if indata.ndim > 1 and indata.shape[1] > 1:
            mono = indata.mean(axis=1).astype(np.float32)
        else:
            mono = indata.flatten().astype(np.float32)

        self._current_buffer.append_chunk(mono.copy())

    async def _background_capture(
        self, buffer: TrackBuffer, track: TrackRecord, max_seconds: float
    ) -> None:
        """Continue capturing until track ends or max time reached."""
        duration = track.duration_sec or max_seconds

        # Wait for track to finish (or max time)
        remaining = min(duration, max_seconds) - buffer.duration_sec
        if remaining > 0:
            await asyncio.sleep(remaining + 2)  # +2s margin

        buffer.mark_complete()
        self.stop_capture()

        # Pause Spotify to prevent it from auto-playing the next track
        await self.spotify.pause_playback()

    def stop_capture(self) -> None:
        """Stop the audio capture stream."""
        self._capturing = False
        if self._stream:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    @property
    def is_capturing(self) -> bool:
        return self._capturing
