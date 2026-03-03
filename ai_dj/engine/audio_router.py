"""Audio device routing and BlackHole configuration.

Manages audio I/O devices:
- Main output: channels 1-2 (to PA via BlackHole or audio interface)
- Spotify capture input: channels 3-4 (from BlackHole, for Spotify audio capture)
- Crowd mic input: separate device (directional mic)
- Headphone cue: channels 3-4 on audio interface (Phase 2)
"""

from __future__ import annotations

import logging
from typing import Optional

import sounddevice as sd
import numpy as np

logger = logging.getLogger(__name__)


def list_audio_devices() -> list[dict]:
    """List all available audio devices with their properties."""
    devices = sd.query_devices()
    result = []
    for i, d in enumerate(devices):
        result.append({
            "index": i,
            "name": d["name"],
            "max_input_channels": d["max_input_channels"],
            "max_output_channels": d["max_output_channels"],
            "default_samplerate": d["default_samplerate"],
            "is_input": d["max_input_channels"] > 0,
            "is_output": d["max_output_channels"] > 0,
        })
    return result


def find_device(name_pattern: str, kind: str = "output") -> Optional[int]:
    """Find a device index by name pattern.

    Args:
        name_pattern: Partial name match (case-insensitive)
        kind: "input" or "output"

    Returns:
        Device index or None
    """
    devices = sd.query_devices()
    pattern = name_pattern.lower()
    for i, d in enumerate(devices):
        if pattern in d["name"].lower():
            if kind == "output" and d["max_output_channels"] > 0:
                return i
            elif kind == "input" and d["max_input_channels"] > 0:
                return i
    return None


def find_blackhole(channels: int = 16) -> Optional[int]:
    """Find BlackHole virtual audio device.

    Args:
        channels: Expected channel count (2, 16, or 64)

    Returns:
        Device index or None
    """
    return find_device(f"BlackHole {channels}ch", kind="output")


def check_audio_setup() -> dict:
    """Check the audio setup and return a status report."""
    report = {
        "blackhole_found": False,
        "blackhole_device": None,
        "default_output": None,
        "default_input": None,
        "devices": list_audio_devices(),
        "issues": [],
    }

    # Check for BlackHole
    bh_idx = find_blackhole(16) or find_blackhole(2)
    if bh_idx is not None:
        report["blackhole_found"] = True
        report["blackhole_device"] = report["devices"][bh_idx]
    else:
        report["issues"].append(
            "BlackHole not found. Install it: brew install blackhole-16ch"
        )

    # Default devices
    try:
        default_out = sd.query_devices(kind="output")
        report["default_output"] = {
            "name": default_out["name"],
            "channels": default_out["max_output_channels"],
        }
    except Exception:
        report["issues"].append("No default output device found")

    try:
        default_in = sd.query_devices(kind="input")
        report["default_input"] = {
            "name": default_in["name"],
            "channels": default_in["max_input_channels"],
        }
    except Exception:
        report["issues"].append("No default input device found")

    return report


class AudioRouter:
    """Manages audio device routing for the DJ system."""

    def __init__(
        self,
        output_device: Optional[int | str] = None,
        capture_device: Optional[int | str] = None,
        crowd_mic_device: Optional[int | str] = None,
        sr: int = 44100,
        buffer_size: int = 512,
    ):
        self.sr = sr
        self.buffer_size = buffer_size

        # Resolve device indices
        self.output_device = self._resolve_device(output_device, "output")
        self.capture_device = self._resolve_device(capture_device, "input")
        self.crowd_mic_device = self._resolve_device(crowd_mic_device, "input")

        logger.info(f"Audio router initialized:")
        logger.info(f"  Output: {self._device_name(self.output_device)}")
        logger.info(f"  Capture: {self._device_name(self.capture_device)}")
        logger.info(f"  Crowd mic: {self._device_name(self.crowd_mic_device)}")

    def _resolve_device(self, device: Optional[int | str], kind: str) -> Optional[int]:
        if device is None:
            return None
        if isinstance(device, int):
            return device
        return find_device(str(device), kind)

    def _device_name(self, device_idx: Optional[int]) -> str:
        if device_idx is None:
            return "(default)"
        try:
            return sd.query_devices(device_idx)["name"]
        except Exception:
            return f"(device {device_idx})"

    def get_output_stream_kwargs(self) -> dict:
        """Get kwargs for opening an output stream."""
        kwargs: dict = {
            "samplerate": self.sr,
            "blocksize": self.buffer_size,
            "channels": 2,
            "dtype": "float32",
        }
        if self.output_device is not None:
            kwargs["device"] = self.output_device
        return kwargs

    def get_capture_stream_kwargs(self) -> dict:
        """Get kwargs for opening a capture input stream (BlackHole)."""
        kwargs: dict = {
            "samplerate": self.sr,
            "blocksize": self.buffer_size,
            "channels": 2,
            "dtype": "float32",
        }
        if self.capture_device is not None:
            kwargs["device"] = self.capture_device
        return kwargs
