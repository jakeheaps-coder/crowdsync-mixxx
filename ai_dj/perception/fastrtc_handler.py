"""FastRTC stream handler: receives camera + crowd mic from browser via WebRTC.

Routes incoming frames/audio to both local fast analyzers and Gemini Live.
Mounts on the FastAPI server.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional

import numpy as np

from perception.vision_local import OpticalFlowAnalyzer
from perception.audio_local import CrowdAudioAnalyzer
from perception.gemini_live import GeminiLiveSession, GeminiLiveFallback
from perception.fusion import PerceptionFusion

logger = logging.getLogger(__name__)


class CrowdPerceptionHandler:
    """Handles incoming WebRTC streams and routes to all analyzers.

    This is the main entry point for all crowd perception data.
    FastRTC delivers frames and audio chunks here.
    """

    def __init__(
        self,
        gemini: GeminiLiveSession | GeminiLiveFallback,
        fusion: PerceptionFusion,
        camera_fps: int = 15,
        gemini_fps: int = 1,
        audio_sr: int = 44100,
    ):
        self.vision = OpticalFlowAnalyzer(fps=camera_fps)
        self.audio_analyzer = CrowdAudioAnalyzer(sr=audio_sr)
        self.gemini = gemini
        self.fusion = fusion

        self._gemini_fps = gemini_fps
        self._last_gemini_frame_time: float = 0.0
        self._frame_count: int = 0
        self._audio_chunk_count: int = 0

        # Wire Gemini updates to fusion
        if isinstance(gemini, GeminiLiveSession):
            gemini.on_update = self._on_gemini_update

    def process_video_frame(self, frame: np.ndarray) -> float:
        """Process a camera frame from FastRTC.

        Routes to:
        1. Local optical flow analyzer (every frame, 15 FPS)
        2. Gemini Live API (downsampled to 1 FPS)

        Returns the current fused crowd energy (0-100).
        """
        self._frame_count += 1

        # Local fast analysis (every frame)
        energy_visual = self.vision.process_frame(frame)
        self.fusion.update_visual(energy_visual)

        # Gemini (1 FPS)
        now = time.time()
        if now - self._last_gemini_frame_time >= 1.0 / self._gemini_fps:
            self._last_gemini_frame_time = now
            # Send to Gemini asynchronously (don't block the frame pipeline)
            asyncio.create_task(self.gemini.send_frame(frame))

        return self.fusion.state.energy

    def process_audio_chunk(self, audio: np.ndarray) -> float:
        """Process a crowd mic audio chunk from FastRTC.

        Routes to:
        1. Local audio analyzer (every chunk)
        2. Gemini Live API (continuous)

        Returns the current fused crowd energy (0-100).
        """
        self._audio_chunk_count += 1

        # Local fast analysis
        result = self.audio_analyzer.process_chunk(audio)
        self.fusion.update_audio(
            result["energy_audio"],
            result.get("brightness", 50.0),
        )

        # Gemini (continuous — send every chunk, Gemini handles batching internally)
        asyncio.create_task(
            self.gemini.send_audio(audio, sr=self.audio_analyzer.sr)
        )

        return self.fusion.state.energy

    def _on_gemini_update(self, data: dict) -> None:
        """Callback when Gemini Live returns a new analysis."""
        self.fusion.update_gemini(
            energy=data.get("energy", 50),
            mood=data.get("mood", "neutral"),
            events=data.get("engagement_cues"),
            genre_suggestion=data.get("genre_suggestion"),
            energy_trajectory=data.get("energy_trajectory"),
        )

    def get_state(self) -> dict:
        """Get full perception state for UI/API."""
        crowd = self.fusion.get_state()
        gemini = self.gemini.latest_result

        return {
            "crowd_energy": crowd.energy,
            "energy_visual": crowd.energy_visual,
            "energy_audio": crowd.energy_audio,
            "energy_gemini": crowd.energy_gemini,
            "mood": crowd.mood,
            "events": crowd.events,
            "brightness": crowd.brightness,
            "gemini_genre_suggestion": gemini.get("genre_suggestion"),
            "gemini_energy_trajectory": gemini.get("energy_trajectory"),
            "gemini_notable": gemini.get("notable"),
            "frames_processed": self._frame_count,
            "audio_chunks_processed": self._audio_chunk_count,
        }

    def reset(self) -> None:
        """Reset all analyzers."""
        self.vision.reset()
        self.audio_analyzer.reset()
        self._frame_count = 0
        self._audio_chunk_count = 0
