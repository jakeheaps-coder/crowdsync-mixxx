"""Pre-buffer system for incoming tracks.

Caches the next track's audio while the current track plays.
Handles streaming sources (SoundCloud HLS, Spotify capture) that arrive
in chunks, and provides a fallback loop if the buffer isn't ready in time.
"""

from __future__ import annotations

import asyncio
import logging
import numpy as np
from enum import Enum
from typing import Optional, Callable

logger = logging.getLogger(__name__)


class BufferState(Enum):
    EMPTY = "empty"
    LOADING = "loading"
    PARTIAL = "partial"      # Some audio buffered, not enough for transition
    READY = "ready"          # Enough audio for transition (>= min_seconds)
    COMPLETE = "complete"    # Entire track buffered


class TrackBuffer:
    """Buffer for a single track's audio data."""

    def __init__(self, sr: int = 44100, channels: int = 2, min_seconds: float = 60.0):
        self.sr = sr
        self.channels = channels
        self.min_seconds = min_seconds
        self.min_samples = int(min_seconds * sr)

        self._chunks: list[np.ndarray] = []
        self._total_samples: int = 0
        self._audio: Optional[np.ndarray] = None  # Concatenated when ready
        self.state = BufferState.EMPTY
        self.gain_db: float = 0.0  # Loudness normalization gain

        # Metadata (set by the source adapter)
        self.track_id: Optional[int] = None
        self.title: str = ""
        self.artist: str = ""

    def append_chunk(self, chunk: np.ndarray) -> None:
        """Append an audio chunk to the buffer.

        Args:
            chunk: float32 numpy array, shape (samples,) for mono or (samples, channels) for stereo
        """
        if self.state == BufferState.EMPTY:
            self.state = BufferState.LOADING

        self._chunks.append(chunk)
        self._total_samples += chunk.shape[0]

        if self._total_samples >= self.min_samples and self.state != BufferState.COMPLETE:
            self.state = BufferState.READY
            logger.info(
                f"Buffer ready: {self.artist} - {self.title} "
                f"({self._total_samples / self.sr:.1f}s buffered)"
            )

    def mark_complete(self) -> None:
        """Mark the buffer as complete (entire track received)."""
        self.state = BufferState.COMPLETE
        logger.info(
            f"Buffer complete: {self.artist} - {self.title} "
            f"({self._total_samples / self.sr:.1f}s total)"
        )

    def get_audio(self) -> Optional[np.ndarray]:
        """Get the full concatenated audio array.

        Returns None if buffer is empty.
        Concatenates chunks on first call, then caches.
        """
        if not self._chunks:
            return None

        if self._audio is None:
            self._audio = np.concatenate(self._chunks, axis=0)
            self._chunks = [self._audio]  # Keep single chunk for future appends

        return self._audio

    @property
    def duration_sec(self) -> float:
        return self._total_samples / self.sr

    @property
    def is_ready(self) -> bool:
        return self.state in (BufferState.READY, BufferState.COMPLETE)

    def clear(self) -> None:
        """Clear the buffer."""
        self._chunks.clear()
        self._audio = None
        self._total_samples = 0
        self.state = BufferState.EMPTY
        self.track_id = None
        self.title = ""
        self.artist = ""
        self.gain_db = 0.0


class LoopFallback:
    """Emergency loop: loops the last N bars of the current track when next track isn't ready."""

    def __init__(self, bars: int = 8, bpm: float = 120.0, sr: int = 44100):
        self.bars = bars
        self.bpm = bpm
        self.sr = sr
        self._loop_audio: Optional[np.ndarray] = None
        self._loop_position: int = 0

    def prepare_loop(self, audio: np.ndarray, bpm: float) -> None:
        """Prepare a loop from the end of the given audio.

        Extracts the last N bars and prepares it for seamless looping.
        """
        self.bpm = bpm
        beats_per_bar = 4
        total_beats = self.bars * beats_per_bar
        beat_duration = 60.0 / bpm
        loop_duration = total_beats * beat_duration
        loop_samples = int(loop_duration * self.sr)

        if len(audio) < loop_samples:
            self._loop_audio = audio
        else:
            self._loop_audio = audio[-loop_samples:]

        # Apply a short crossfade at the loop point for seamless looping
        fade_samples = min(int(0.01 * self.sr), len(self._loop_audio) // 4)  # 10ms fade
        if fade_samples > 0 and self._loop_audio is not None:
            fade_in = np.linspace(0, 1, fade_samples, dtype=np.float32)
            fade_out = np.linspace(1, 0, fade_samples, dtype=np.float32)

            if self._loop_audio.ndim == 1:
                self._loop_audio[:fade_samples] *= fade_in
                self._loop_audio[-fade_samples:] *= fade_out
            else:
                self._loop_audio[:fade_samples] *= fade_in[:, np.newaxis]
                self._loop_audio[-fade_samples:] *= fade_out[:, np.newaxis]

        self._loop_position = 0
        logger.info(f"Loop prepared: {self.bars} bars at {bpm} BPM ({loop_duration:.1f}s)")

    def get_samples(self, num_samples: int) -> Optional[np.ndarray]:
        """Get the next chunk of loop audio.

        Returns None if no loop is prepared.
        Loops seamlessly.
        """
        if self._loop_audio is None:
            return None

        loop_len = len(self._loop_audio)
        output = np.empty(num_samples, dtype=np.float32) if self._loop_audio.ndim == 1 else \
                 np.empty((num_samples, self._loop_audio.shape[1]), dtype=np.float32)

        written = 0
        while written < num_samples:
            remaining = num_samples - written
            available = loop_len - self._loop_position
            take = min(remaining, available)

            output[written:written + take] = self._loop_audio[self._loop_position:self._loop_position + take]
            written += take
            self._loop_position += take

            if self._loop_position >= loop_len:
                self._loop_position = 0

        return output

    @property
    def is_prepared(self) -> bool:
        return self._loop_audio is not None

    def clear(self) -> None:
        self._loop_audio = None
        self._loop_position = 0
