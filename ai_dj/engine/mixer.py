"""Dual-deck mixer: the heart of the audio engine.

Two decks (A and B) with a crossfader, independent volume/gain,
beat-aligned playback, and normalization. Uses sounddevice for audio I/O
with numpy-based mixing in the callback for low latency.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Callable

import numpy as np
import sounddevice as sd

from engine.normalize import db_to_linear
from engine.buffer import TrackBuffer, LoopFallback

logger = logging.getLogger(__name__)


class DeckState(Enum):
    EMPTY = "empty"
    LOADED = "loaded"
    PLAYING = "playing"
    PAUSED = "paused"


@dataclass
class Deck:
    """A single DJ deck holding one track."""
    name: str  # "A" or "B"
    state: DeckState = DeckState.EMPTY
    audio: Optional[np.ndarray] = None
    position: int = 0          # Current playback position in samples
    sr: int = 44100
    gain_db: float = 0.0      # Loudness normalization gain
    volume: float = 1.0       # 0.0-1.0 fader
    eq_low: float = 1.0       # Low EQ multiplier (0-1.5)
    eq_mid: float = 1.0       # Mid EQ multiplier
    eq_high: float = 1.0      # High EQ multiplier

    # Stems — when available, mixing happens at the stem level
    stem_vocals: Optional[np.ndarray] = None
    stem_drums: Optional[np.ndarray] = None
    stem_bass: Optional[np.ndarray] = None
    stem_other: Optional[np.ndarray] = None
    stem_vocal_vol: float = 1.0    # Independent stem volume controls
    stem_drums_vol: float = 1.0
    stem_bass_vol: float = 1.0
    stem_other_vol: float = 1.0
    has_stems: bool = False

    # DJ play window — only play between cue_in and mix_out
    cue_in_samples: int = 0    # Where to start playing (skip intro)
    mix_out_samples: int = 0   # Where to signal "ready for transition" (don't play to the end)
    play_duration_sec: float = 0.0  # How long we actually play (mix_out - cue_in)

    # Track metadata
    track_id: Optional[int] = None
    title: str = ""
    artist: str = ""
    bpm: float = 120.0
    key: str = ""
    duration_sec: float = 0.0

    @property
    def position_sec(self) -> float:
        return self.position / self.sr if self.sr else 0.0

    @property
    def remaining_sec(self) -> float:
        """Seconds remaining until mix-out point (not end of track)."""
        if self.audio is None:
            return 0.0
        end = self.mix_out_samples if self.mix_out_samples > 0 else len(self.audio)
        return max(0.0, (end - self.position) / self.sr)

    @property
    def progress(self) -> float:
        """0.0-1.0 playback progress within the play window."""
        if self.play_duration_sec <= 0:
            return 0.0
        played = (self.position - self.cue_in_samples) / self.sr
        return min(1.0, max(0.0, played / self.play_duration_sec))

    def load(
        self,
        audio: np.ndarray,
        gain_db: float = 0.0,
        track_id: Optional[int] = None,
        title: str = "",
        artist: str = "",
        bpm: float = 120.0,
        key: str = "",
        cue_in_sec: float = 0.0,
        mix_out_sec: float = 0.0,
    ) -> None:
        """Load a track into the deck with DJ play window.

        Args:
            cue_in_sec: Where to start playing (skip intro, jump to the good part)
            mix_out_sec: Where to signal "ready for transition" (0 = end of track)
        """
        self.audio = audio.astype(np.float32) if audio.dtype != np.float32 else audio
        self.gain_db = gain_db
        self.track_id = track_id
        self.title = title
        self.artist = artist
        self.bpm = bpm
        self.key = key
        self.duration_sec = len(audio) / self.sr

        # Set DJ play window
        self.cue_in_samples = int(cue_in_sec * self.sr)
        self.position = self.cue_in_samples  # Start at cue-in point

        if mix_out_sec > 0:
            self.mix_out_samples = int(mix_out_sec * self.sr)
        else:
            self.mix_out_samples = len(audio)  # Default: play to end

        self.play_duration_sec = (self.mix_out_samples - self.cue_in_samples) / self.sr

        self.state = DeckState.LOADED
        logger.info(
            f"Deck {self.name}: {artist} - {title} "
            f"(cue={cue_in_sec:.0f}s, out={mix_out_sec:.0f}s, play={self.play_duration_sec:.0f}s)"
        )

    def get_samples(self, num_samples: int) -> np.ndarray:
        """Get the next chunk of audio from this deck.

        If stems are available, mixes from individual stem arrays with
        independent volume control. This enables vocal isolation, drum
        swaps, and other stem-based DJ techniques during transitions.

        Falls back to the full audio mix if stems aren't loaded.
        """
        if self.state != DeckState.PLAYING or self.audio is None:
            return np.zeros(num_samples, dtype=np.float32)

        # Stop at mix_out_samples, not at the end of the full track
        end_point = self.mix_out_samples if self.mix_out_samples > 0 else len(self.audio)
        remaining = end_point - self.position
        if remaining <= 0:
            self.state = DeckState.EMPTY
            return np.zeros(num_samples, dtype=np.float32)

        take = min(num_samples, remaining)

        if self.has_stems and self.stem_vocals is not None:
            # MIX FROM STEMS — this is what makes transitions sound pro
            chunk = np.zeros(take, dtype=np.float32)

            if self.stem_vocals is not None and self.stem_vocal_vol > 0.01:
                chunk += self.stem_vocals[self.position:self.position + take] * self.stem_vocal_vol
            if self.stem_drums is not None and self.stem_drums_vol > 0.01:
                chunk += self.stem_drums[self.position:self.position + take] * self.stem_drums_vol
            if self.stem_bass is not None and self.stem_bass_vol > 0.01:
                chunk += self.stem_bass[self.position:self.position + take] * self.stem_bass_vol
            if self.stem_other is not None and self.stem_other_vol > 0.01:
                chunk += self.stem_other[self.position:self.position + take] * self.stem_other_vol
        else:
            # Fallback: use full audio mix
            chunk = self.audio[self.position:self.position + take].copy()

        self.position += take

        # Pad with zeros if we reached the end
        if take < num_samples:
            chunk = np.concatenate([chunk, np.zeros(num_samples - take, dtype=np.float32)])
            self.state = DeckState.EMPTY

        # Apply gain normalization
        if self.gain_db != 0.0:
            chunk *= db_to_linear(self.gain_db)

        # Apply volume
        chunk *= self.volume

        return chunk

    def play(self) -> None:
        if self.state in (DeckState.LOADED, DeckState.PAUSED):
            self.state = DeckState.PLAYING

    def pause(self) -> None:
        if self.state == DeckState.PLAYING:
            self.state = DeckState.PAUSED

    def stop(self) -> None:
        self.state = DeckState.EMPTY
        self.position = 0

    def seek(self, position_sec: float) -> None:
        self.position = int(position_sec * self.sr)
        if self.audio is not None:
            self.position = max(0, min(self.position, len(self.audio)))


class CrossfadeType(Enum):
    LINEAR = "linear"
    EQUAL_POWER = "equal_power"


class DJMixer:
    """Dual-deck DJ mixer with crossfader and audio output."""

    def __init__(
        self,
        sr: int = 44100,
        buffer_size: int = 512,
        output_device: Optional[int] = None,
        crossfade_type: CrossfadeType = CrossfadeType.EQUAL_POWER,
        spatial_mode: bool = False,
    ):
        self.sr = sr
        self.buffer_size = buffer_size
        self.crossfade_type = crossfade_type
        self.spatial_mode = spatial_mode  # True = 8ch stem output for Spat Revolution

        self.deck_a = Deck(name="A", sr=sr)
        self.deck_b = Deck(name="B", sr=sr)
        self.active_deck: str = "A"  # Which deck is currently "main"

        # Crossfader: 0.0 = full A, 0.5 = center, 1.0 = full B
        self._crossfader: float = 0.0

        # Master volume
        self.master_volume: float = 0.85

        # Phase-based volume management
        self._target_volume: float = 0.85
        self._volume_ramp_rate: float = 0.005  # Per callback (~5 sec ramp at 30Hz)

        # Announcement channel (for TTS voice announcements)
        self._announcement_audio: Optional[np.ndarray] = None
        self._announcement_pos: int = 0
        self._announcement_playing: bool = False
        self._announcement_volume: float = 0.9

        # Loop fallback
        self.loop_fallback = LoopFallback(sr=sr)

        # Audio stream
        self._stream: Optional[sd.OutputStream] = None
        self._output_device = output_device
        self._running = False
        self._lock = threading.Lock()

        # Callbacks
        self._on_deck_empty: Optional[Callable[[str], None]] = None
        self._on_position_update: Optional[Callable[[str, float, float], None]] = None

    @property
    def crossfader(self) -> float:
        return self._crossfader

    @crossfader.setter
    def crossfader(self, value: float) -> None:
        self._crossfader = max(0.0, min(1.0, value))

    def set_phase_volume(self, volume_db: float) -> None:
        """Set target volume for the current phase. Ramps smoothly over ~5 seconds.

        Args:
            volume_db: Target volume in dB (0=silence, 73=dinner, 90=dancing)
        """
        if volume_db <= 0:
            self._target_volume = 0.0
        else:
            # Convert dB target to a 0-1 multiplier (rough mapping)
            # 70 dB → ~0.3, 80 dB → ~0.6, 90 dB → ~0.85, 95 dB → ~1.0
            self._target_volume = min(1.0, max(0.0, (volume_db - 60) / 35))

        logger.info(f"Phase volume target: {volume_db} dB → master={self._target_volume:.2f}")

    def get_deck(self, name: str) -> Deck:
        return self.deck_a if name == "A" else self.deck_b

    def get_active_deck(self) -> Deck:
        return self.get_deck(self.active_deck)

    def get_inactive_deck(self) -> Deck:
        return self.deck_b if self.active_deck == "A" else self.deck_a

    @property
    def announcement_playing(self) -> bool:
        return self._announcement_playing

    def play_announcement(self, audio: np.ndarray) -> None:
        """Inject a TTS announcement into the audio output.

        The announcement is mixed on top of the (ducked) music.
        In spatial mode, it's sent on all channels equally.
        """
        self._announcement_audio = audio.astype(np.float32)
        self._announcement_pos = 0
        self._announcement_playing = True

    def start(self) -> None:
        """Start audio output stream.

        In spatial_mode, outputs 8 channels (4 stems × 2 decks) for Spat Revolution.
        Otherwise outputs 1 channel (mono mix).
        """
        if self._running:
            return

        channels = 8 if self.spatial_mode else 1
        callback = self._audio_callback_spatial if self.spatial_mode else self._audio_callback

        kwargs = {
            "samplerate": self.sr,
            "blocksize": self.buffer_size,
            "channels": channels,
            "dtype": "float32",
            "callback": callback,
        }
        if self._output_device is not None:
            kwargs["device"] = self._output_device

        self._stream = sd.OutputStream(**kwargs)
        self._stream.start()
        self._running = True
        logger.info(f"Mixer started ({'spatial 8ch' if self.spatial_mode else 'mono'})")

    def stop(self) -> None:
        """Stop audio output stream."""
        self._running = False
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        logger.info("Mixer stopped")

    def _audio_callback(
        self,
        outdata: np.ndarray,
        frames: int,
        time_info: dict,
        status: sd.CallbackFlags,
    ) -> None:
        """Audio output callback — runs in a real-time thread.

        Must be fast and non-blocking. No Python allocations, no locks, no I/O.
        """
        if status:
            logger.warning(f"Audio callback status: {status}")

        num_samples = frames

        # Get audio from both decks
        audio_a = self.deck_a.get_samples(num_samples)
        audio_b = self.deck_b.get_samples(num_samples)

        # Apply crossfader
        gain_a, gain_b = self._crossfader_gains()
        mixed = audio_a * gain_a + audio_b * gain_b

        # Smooth volume ramping toward phase target
        if abs(self.master_volume - self._target_volume) > 0.001:
            if self.master_volume < self._target_volume:
                self.master_volume = min(self._target_volume, self.master_volume + self._volume_ramp_rate)
            else:
                self.master_volume = max(self._target_volume, self.master_volume - self._volume_ramp_rate)

        # Master volume
        mixed *= self.master_volume

        # Mix in announcement audio on top of music (for TTS voice)
        if self._announcement_playing and self._announcement_audio is not None:
            ann_remaining = len(self._announcement_audio) - self._announcement_pos
            take = min(num_samples, ann_remaining)
            if take > 0:
                mixed[:take] += self._announcement_audio[
                    self._announcement_pos:self._announcement_pos + take
                ] * self._announcement_volume
                self._announcement_pos += take
            if self._announcement_pos >= len(self._announcement_audio):
                self._announcement_playing = False
                self._announcement_pos = 0

        # Clip to prevent distortion
        np.clip(mixed, -1.0, 1.0, out=mixed)

        # Write to output
        outdata[:, 0] = mixed

        # Check if active deck is empty (trigger next track load)
        active = self.get_active_deck()
        if active.state == DeckState.EMPTY and self._on_deck_empty:
            # Schedule callback outside audio thread
            threading.Thread(
                target=self._on_deck_empty,
                args=(active.name,),
                daemon=True,
            ).start()

    def _crossfader_gains(self) -> tuple[float, float]:
        """Compute per-deck gains from crossfader position."""
        cf = self._crossfader

        if self.crossfade_type == CrossfadeType.EQUAL_POWER:
            # Equal power: maintains constant loudness across the crossfade
            gain_a = float(np.cos(cf * np.pi / 2))
            gain_b = float(np.sin(cf * np.pi / 2))
        else:
            # Linear
            gain_a = 1.0 - cf
            gain_b = cf

        return gain_a, gain_b

    def _audio_callback_spatial(
        self,
        outdata: np.ndarray,
        frames: int,
        time_info: dict,
        status: sd.CallbackFlags,
    ) -> None:
        """8-channel audio callback for spatial mode.

        Outputs stems on separate channels so Spat Revolution can position each
        independently. Channel mapping:
          Ch 1: Deck A Vocals    Ch 5: Deck B Vocals
          Ch 2: Deck A Drums     Ch 6: Deck B Drums
          Ch 3: Deck A Bass      Ch 7: Deck B Bass
          Ch 4: Deck A Other     Ch 8: Deck B Other

        Volume, gain, and crossfader are applied per-stem. The spatial
        controller handles 3D positioning via OSC.
        """
        if status:
            logger.warning(f"Audio callback status: {status}")

        n = frames
        gain_a, gain_b = self._crossfader_gains()

        # Volume ramping (same as mono callback)
        if abs(self.master_volume - self._target_volume) > 0.001:
            if self.master_volume < self._target_volume:
                self.master_volume = min(self._target_volume, self.master_volume + self._volume_ramp_rate)
            else:
                self.master_volume = max(self._target_volume, self.master_volume - self._volume_ramp_rate)

        mv = self.master_volume

        # Get stems from each deck — falls back to full audio on all channels
        # if stems aren't loaded
        for deck, gain, ch_offset in [
            (self.deck_a, gain_a, 0),
            (self.deck_b, gain_b, 4),
        ]:
            if deck.state != DeckState.PLAYING or deck.audio is None:
                outdata[:, ch_offset:ch_offset + 4] = 0.0
                continue

            end_point = deck.mix_out_samples if deck.mix_out_samples > 0 else len(deck.audio)
            remaining = end_point - deck.position
            if remaining <= 0:
                outdata[:, ch_offset:ch_offset + 4] = 0.0
                deck.state = DeckState.EMPTY
                continue

            take = min(n, remaining)
            pos = deck.position

            # Apply gain normalization
            norm = db_to_linear(deck.gain_db) if deck.gain_db != 0.0 else 1.0
            vol = deck.volume * gain * mv * norm

            if deck.has_stems and deck.stem_vocals is not None:
                # Output each stem to its own channel
                stems = [
                    (deck.stem_vocals, deck.stem_vocal_vol),
                    (deck.stem_drums, deck.stem_drums_vol),
                    (deck.stem_bass, deck.stem_bass_vol),
                    (deck.stem_other, deck.stem_other_vol),
                ]
                for i, (stem_audio, stem_vol) in enumerate(stems):
                    ch = ch_offset + i
                    if stem_audio is not None and stem_vol > 0.01:
                        chunk = stem_audio[pos:pos + take] * stem_vol * vol
                        outdata[:take, ch] = chunk
                        if take < n:
                            outdata[take:, ch] = 0.0
                    else:
                        outdata[:, ch] = 0.0
            else:
                # No stems — duplicate full audio to all 4 channels (each at 25%)
                chunk = deck.audio[pos:pos + take] * vol * 0.25
                for i in range(4):
                    outdata[:take, ch_offset + i] = chunk
                    if take < n:
                        outdata[take:, ch_offset + i] = 0.0

            deck.position += take
            if take < n:
                deck.state = DeckState.EMPTY

        # Announcement: mix into all 8 channels equally
        if self._announcement_playing and self._announcement_audio is not None:
            ann_remaining = len(self._announcement_audio) - self._announcement_pos
            take = min(n, ann_remaining)
            if take > 0:
                ann_chunk = self._announcement_audio[
                    self._announcement_pos:self._announcement_pos + take
                ] * self._announcement_volume
                for ch in range(8):
                    outdata[:take, ch] += ann_chunk
                self._announcement_pos += take
            if self._announcement_pos >= len(self._announcement_audio):
                self._announcement_playing = False
                self._announcement_pos = 0

        # Clip all channels
        np.clip(outdata, -1.0, 1.0, out=outdata)

        # Check deck empty
        active = self.get_active_deck()
        if active.state == DeckState.EMPTY and self._on_deck_empty:
            threading.Thread(
                target=self._on_deck_empty,
                args=(active.name,),
                daemon=True,
            ).start()

    def set_on_deck_empty(self, callback: Callable[[str], None]) -> None:
        """Set callback for when the active deck runs out of audio."""
        self._on_deck_empty = callback

    def get_state(self) -> dict:
        """Get full mixer state for UI updates."""
        return {
            "deck_a": {
                "state": self.deck_a.state.value,
                "title": self.deck_a.title,
                "artist": self.deck_a.artist,
                "bpm": self.deck_a.bpm,
                "key": self.deck_a.key,
                "position_sec": round(self.deck_a.position_sec, 1),
                "duration_sec": round(self.deck_a.duration_sec, 1),
                "remaining_sec": round(self.deck_a.remaining_sec, 1),
                "progress": round(self.deck_a.progress, 3),
                "volume": self.deck_a.volume,
            },
            "deck_b": {
                "state": self.deck_b.state.value,
                "title": self.deck_b.title,
                "artist": self.deck_b.artist,
                "bpm": self.deck_b.bpm,
                "key": self.deck_b.key,
                "position_sec": round(self.deck_b.position_sec, 1),
                "duration_sec": round(self.deck_b.duration_sec, 1),
                "remaining_sec": round(self.deck_b.remaining_sec, 1),
                "progress": round(self.deck_b.progress, 3),
                "volume": self.deck_b.volume,
            },
            "crossfader": round(self._crossfader, 3),
            "active_deck": self.active_deck,
            "master_volume": self.master_volume,
            "is_running": self._running,
            "spatial_mode": self.spatial_mode,
            "announcement_playing": self._announcement_playing,
        }
