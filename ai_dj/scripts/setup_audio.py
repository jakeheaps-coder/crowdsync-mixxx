#!/usr/bin/env python3
"""Audio setup script: check/install BlackHole and verify audio routing.

Run this before your first DJ session to ensure everything is configured.

Usage:
    python scripts/setup_audio.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


def check_blackhole() -> bool:
    """Check if BlackHole is installed."""
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        for d in devices:
            if "blackhole" in d["name"].lower():
                print(f"  BlackHole found: {d['name']} ({d['max_output_channels']}ch)")
                return True
    except Exception:
        pass
    return False


def check_ffmpeg() -> bool:
    """Check if ffmpeg is installed."""
    try:
        result = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True)
        version = result.stdout.split("\n")[0]
        print(f"  ffmpeg: {version}")
        return True
    except FileNotFoundError:
        return False


def main():
    print("=" * 60)
    print("  CrowdSync AI DJ — Audio Setup Check")
    print("=" * 60)
    print()

    all_good = True

    # 1. BlackHole
    print("[1/4] Checking BlackHole virtual audio driver...")
    if check_blackhole():
        print("  OK")
    else:
        print("  NOT FOUND")
        print()
        print("  Install BlackHole 16ch:")
        print("    brew install blackhole-16ch")
        print()
        print("  After installing, create an Aggregate Device in Audio MIDI Setup:")
        print("  1. Open 'Audio MIDI Setup' (Spotlight search)")
        print("  2. Click '+' → Create Aggregate Device")
        print("  3. Check your audio interface AND BlackHole 16ch")
        print("  4. Set BlackHole as the default output in System Settings")
        print()
        all_good = False

    # 2. ffmpeg
    print("[2/4] Checking ffmpeg (for SoundCloud HLS decoding)...")
    if check_ffmpeg():
        print("  OK")
    else:
        print("  NOT FOUND")
        print("  Install: brew install ffmpeg")
        all_good = False

    # 3. Audio devices
    print("[3/4] Listing audio devices...")
    try:
        import sounddevice as sd
        print(f"  Default output: {sd.query_devices(kind='output')['name']}")
        print(f"  Default input:  {sd.query_devices(kind='input')['name']}")
        print()
        print("  All devices:")
        for i, d in enumerate(sd.query_devices()):
            direction = ""
            if d["max_input_channels"] > 0 and d["max_output_channels"] > 0:
                direction = "I/O"
            elif d["max_input_channels"] > 0:
                direction = "IN"
            elif d["max_output_channels"] > 0:
                direction = "OUT"
            print(f"    [{i}] {d['name']} ({direction}, {d['default_samplerate']}Hz)")
    except Exception as e:
        print(f"  Error: {e}")
        all_good = False

    # 4. Test audio output
    print()
    print("[4/4] Testing audio output (1 second of 440Hz sine)...")
    try:
        import numpy as np
        import sounddevice as sd

        sr = 44100
        t = np.linspace(0, 1, sr, dtype=np.float32)
        tone = 0.3 * np.sin(2 * np.pi * 440 * t)
        sd.play(tone, sr)
        sd.wait()
        print("  OK — Did you hear a tone?")
    except Exception as e:
        print(f"  Error: {e}")
        all_good = False

    print()
    print("=" * 60)
    if all_good:
        print("  All checks passed! You're ready to DJ.")
    else:
        print("  Some checks failed. Fix the issues above and re-run.")
    print("=" * 60)


if __name__ == "__main__":
    main()
