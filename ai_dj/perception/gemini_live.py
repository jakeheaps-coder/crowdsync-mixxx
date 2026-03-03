"""Gemini Multimodal Live API integration for crowd reasoning.

Maintains a persistent WebSocket connection to Gemini 2.5 Flash.
Receives camera frames (1 FPS) and crowd mic audio (continuous).
Returns structured crowd analysis: energy, mood, engagement cues,
genre suggestions, and energy trajectory recommendations.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from typing import Optional, Callable

import numpy as np
from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an AI DJ's perception system at a wedding reception.
You see the dance floor through a camera and hear the venue through a microphone.
The crowd is primarily 16-50 year olds, centered around ~25.

Your job is to continuously analyze the crowd and provide structured JSON reports.

For each update, respond with ONLY valid JSON in this exact format:
{
  "energy": <0-100 integer>,
  "mood": "<one word: euphoric|excited|engaged|neutral|bored|leaving>",
  "engagement_cues": ["<list: hands_up, dancing, jumping, singing, talking, standing_still, leaving, clapping, phones_out, couples_dancing, groups_forming>"],
  "age_estimate": "<teens|early_20s|late_20s|thirties|forties|mixed>",
  "age_confidence": <0.0-1.0>,
  "floor_count_estimate": <number of people on the dance floor>,
  "genre_suggestion": "<suggested genre: pop, hip-hop, r&b, dance, latin, throwback, or null>",
  "energy_trajectory": "<up|down|hold>",
  "notable": "<brief note about anything significant, or null>"
}

Guidelines:
- Energy 0-100: 0=empty floor, 30=standing around, 50=casual movement, 70=dancing, 90=jumping/euphoric
- age_estimate: Look at the people CURRENTLY ON the dance floor, not seated guests. Estimate their age range.
- genre_suggestion: Only suggest when there's a clear reason. This is a wedding — pop, hip-hop, R&B, dance are the core genres.
- energy_trajectory: "up" if crowd energy is rising, "down" if losing people, "hold" if stable
- floor_count_estimate: Count approximate number of people actively on the dance floor
- Be concise. JSON only, no explanation.
- If venue is dark, rely on audio cues (cheering, singing along = high energy)."""


class GeminiLiveSession:
    """Manages a persistent Gemini Live API session for crowd analysis."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        on_update: Optional[Callable[[dict], None]] = None,
        response_interval: float = 10.0,
    ):
        self.api_key = api_key
        self.model = model
        self.on_update = on_update
        self.response_interval = response_interval

        self._client: Optional[genai.Client] = None
        self._session = None
        self._running = False
        self._last_response_time: float = 0.0
        self._latest_result: dict = {
            "energy": 50,
            "mood": "neutral",
            "engagement_cues": [],
            "genre_suggestion": None,
            "energy_trajectory": "hold",
            "notable": None,
            "age_estimate": "late_20s",
            "age_confidence": 0.0,
            "floor_count_estimate": 0,
        }

    async def start(self) -> None:
        """Initialize the Gemini client and start a Live API session."""
        self._client = genai.Client(api_key=self.api_key)
        self._running = True
        logger.info(f"Gemini Live session starting with model {self.model}")

    async def connect(self) -> None:
        """Establish the Live API connection."""
        if not self._client:
            await self.start()

        config = types.LiveConnectConfig(
            response_modalities=["TEXT"],
            system_instruction=types.Content(
                parts=[types.Part(text=SYSTEM_PROMPT)]
            ),
        )

        try:
            self._session = self._client.aio.live.connect(
                model=self.model,
                config=config,
            )
            logger.info("Gemini Live session connected")
        except Exception as e:
            logger.error(f"Failed to connect Gemini Live: {e}")
            self._session = None

    async def send_frame(self, frame: np.ndarray) -> None:
        """Send a camera frame to Gemini.

        Frame should be a BGR/RGB numpy array. Will be JPEG-encoded and sent.
        Only sends if enough time has passed since last response.
        """
        if not self._session or not self._running:
            return

        # Rate limit: don't flood Gemini
        if time.time() - self._last_response_time < self.response_interval * 0.5:
            return

        try:
            import cv2
            _, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 50])
            image_bytes = jpeg.tobytes()

            await self._session.send(
                input=types.LiveClientContent(
                    turns=[types.Content(
                        role="user",
                        parts=[types.Part(
                            inline_data=types.Blob(
                                mime_type="image/jpeg",
                                data=image_bytes,
                            )
                        )]
                    )]
                )
            )
        except Exception as e:
            logger.debug(f"Failed to send frame to Gemini: {e}")

    async def send_audio(self, audio: np.ndarray, sr: int = 16000) -> None:
        """Send crowd mic audio to Gemini.

        Audio should be float32 mono. Will be converted to PCM16 and sent.
        """
        if not self._session or not self._running:
            return

        try:
            # Convert float32 to PCM16 bytes
            pcm16 = (audio * 32767).astype(np.int16).tobytes()

            await self._session.send(
                input=types.LiveClientContent(
                    turns=[types.Content(
                        role="user",
                        parts=[types.Part(
                            inline_data=types.Blob(
                                mime_type=f"audio/pcm;rate={sr}",
                                data=pcm16,
                            )
                        )]
                    )]
                )
            )
        except Exception as e:
            logger.debug(f"Failed to send audio to Gemini: {e}")

    async def receive_loop(self) -> None:
        """Background loop that receives and parses Gemini responses."""
        if not self._session:
            return

        try:
            async for response in self._session:
                if not self._running:
                    break

                # Extract text from response
                text = ""
                if hasattr(response, "text") and response.text:
                    text = response.text
                elif hasattr(response, "server_content"):
                    sc = response.server_content
                    if sc and hasattr(sc, "model_turn") and sc.model_turn:
                        for part in sc.model_turn.parts:
                            if hasattr(part, "text") and part.text:
                                text += part.text

                if text:
                    self._parse_response(text)

        except Exception as e:
            if self._running:
                logger.error(f"Gemini Live receive error: {e}")

    def _parse_response(self, text: str) -> None:
        """Parse a Gemini JSON response and update state."""
        try:
            # Strip markdown code blocks if present
            cleaned = text.strip()
            if cleaned.startswith("```"):
                lines = cleaned.split("\n")
                cleaned = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

            data = json.loads(cleaned)

            # Validate and update
            if "energy" in data:
                self._latest_result["energy"] = max(0, min(100, int(data["energy"])))
            if "mood" in data:
                self._latest_result["mood"] = str(data["mood"])
            if "engagement_cues" in data:
                self._latest_result["engagement_cues"] = list(data["engagement_cues"])
            if "genre_suggestion" in data:
                self._latest_result["genre_suggestion"] = data["genre_suggestion"]
            if "energy_trajectory" in data:
                self._latest_result["energy_trajectory"] = str(data["energy_trajectory"])
            if "notable" in data:
                self._latest_result["notable"] = data["notable"]
            if "age_estimate" in data:
                self._latest_result["age_estimate"] = str(data["age_estimate"])
            if "age_confidence" in data:
                self._latest_result["age_confidence"] = float(data["age_confidence"])
            if "floor_count_estimate" in data:
                self._latest_result["floor_count_estimate"] = int(data["floor_count_estimate"])

            self._last_response_time = time.time()

            logger.info(
                f"Gemini: energy={self._latest_result['energy']} "
                f"mood={self._latest_result['mood']} "
                f"age={self._latest_result.get('age_estimate', '?')} "
                f"floor={self._latest_result.get('floor_count_estimate', '?')} "
                f"trajectory={self._latest_result['energy_trajectory']}"
            )

            if self.on_update:
                self.on_update(self._latest_result.copy())

        except (json.JSONDecodeError, ValueError) as e:
            logger.debug(f"Failed to parse Gemini response: {e} | text: {text[:100]}")

    @property
    def latest_result(self) -> dict:
        return self._latest_result.copy()

    async def stop(self) -> None:
        """Close the Gemini Live session."""
        self._running = False
        if self._session:
            try:
                await self._session.close()
            except Exception:
                pass
            self._session = None
        logger.info("Gemini Live session stopped")


class GeminiLiveFallback:
    """Fallback when Gemini Live is disabled or unavailable.

    Returns neutral values so the system works without Gemini.
    """

    def __init__(self):
        self._latest_result = {
            "energy": 50,
            "mood": "neutral",
            "engagement_cues": [],
            "genre_suggestion": None,
            "energy_trajectory": "hold",
            "notable": None,
        }

    async def start(self) -> None:
        pass

    async def connect(self) -> None:
        pass

    async def send_frame(self, frame: np.ndarray) -> None:
        pass

    async def send_audio(self, audio: np.ndarray, sr: int = 16000) -> None:
        pass

    async def receive_loop(self) -> None:
        pass

    @property
    def latest_result(self) -> dict:
        return self._latest_result.copy()

    async def stop(self) -> None:
        pass
