"""Local fast crowd audio analysis: RMS energy and spectral features.

Processes audio chunks from the crowd-facing microphone.
Outputs energy_audio score (0-100) and spectral brightness.
"""

from __future__ import annotations

import numpy as np
from collections import deque

import librosa


class CrowdAudioAnalyzer:
    """Real-time crowd audio energy and spectral analysis."""

    def __init__(
        self,
        sr: int = 44100,
        rolling_window_sec: float = 5.0,
        chunks_per_sec: float = 4.0,
    ):
        self.sr = sr
        self.rolling_window = int(rolling_window_sec * chunks_per_sec)

        self._energy_history: deque[float] = deque(maxlen=self.rolling_window)
        self._brightness_history: deque[float] = deque(maxlen=self.rolling_window)
        self._peak_rms: float = 0.01  # Adaptive normalization

    def process_chunk(self, audio: np.ndarray) -> dict:
        """Process an audio chunk from the crowd mic.

        Args:
            audio: float32 numpy array of audio samples (mono)

        Returns:
            dict with energy_audio (0-100), brightness (0-100), is_loud (bool)
        """
        if len(audio) < 512:
            return {"energy_audio": self._get_rolling_energy(), "brightness": 0, "is_loud": False}

        # RMS energy
        rms = float(np.sqrt(np.mean(audio ** 2)))

        # Adaptive peak tracking (slowly decays)
        self._peak_rms = max(self._peak_rms * 0.999, rms, 0.001)

        # Normalize to 0-100
        energy = min(100.0, (rms / self._peak_rms) * 80.0)
        self._energy_history.append(energy)

        # Spectral centroid (brightness indicator)
        # High centroid = cheering/clapping, Low centroid = bass rumble
        centroid = librosa.feature.spectral_centroid(y=audio, sr=self.sr)[0]
        mean_centroid = float(np.mean(centroid))
        # Normalize: 1000Hz = low, 5000Hz = high
        brightness = min(100.0, max(0.0, (mean_centroid - 1000) / 40.0))
        self._brightness_history.append(brightness)

        return {
            "energy_audio": round(self._get_rolling_energy(), 1),
            "brightness": round(float(np.mean(self._brightness_history)), 1),
            "is_loud": rms > self._peak_rms * 0.6,
        }

    def _get_rolling_energy(self) -> float:
        if not self._energy_history:
            return 0.0
        return float(np.mean(self._energy_history))

    def reset(self) -> None:
        self._energy_history.clear()
        self._brightness_history.clear()
        self._peak_rms = 0.01
