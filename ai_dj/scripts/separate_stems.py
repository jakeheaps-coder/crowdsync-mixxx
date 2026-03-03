#!/usr/bin/env python3
"""Batch stem separation using Demucs v4.

Separates each track into 4 stems: vocals, drums, bass, other.
Stores stems alongside the original files in a /stems/ subdirectory.

Usage:
    python scripts/separate_stems.py                    # All unseparated tracks
    python scripts/separate_stems.py --path ~/Music/DJ  # Specific directory
    python scripts/separate_stems.py --track-id 7       # Single track by DB ID
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger(__name__)

STEMS_DIR = Path.home() / "Music" / "DJ" / "stems"


def separate_track(audio_path: str | Path) -> Path | None:
    """Separate a single track into stems using Demucs.

    Creates: stems/{track_name}/vocals.wav, drums.wav, bass.wav, other.wav

    Returns the stems directory path, or None on failure.
    """
    audio_path = Path(audio_path)
    if not audio_path.exists():
        logger.error(f"File not found: {audio_path}")
        return None

    track_name = audio_path.stem
    track_stems_dir = STEMS_DIR / track_name

    # Skip if already separated
    if (track_stems_dir / "vocals.wav").exists():
        logger.info(f"  Already separated: {track_name}")
        return track_stems_dir

    logger.info(f"  Separating: {track_name}...")
    start = time.time()

    # Run demucs — htdemucs is the default model (good quality, reasonable speed)
    cmd = [
        sys.executable, "-m", "demucs",
        "--two-stems=vocals",  # First pass: vocals vs. accompaniment
        "-n", "htdemucs",
        "--out", str(STEMS_DIR),
        str(audio_path),
    ]

    # Actually, let's do full 4-stem separation
    cmd = [
        sys.executable, "-m", "demucs",
        "-n", "htdemucs",       # Hybrid Transformer model (best quality)
        "--out", str(STEMS_DIR),
        str(audio_path),
    ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600,  # 10 min max per track
        )

        if result.returncode != 0:
            logger.error(f"  Demucs failed: {result.stderr[:200]}")
            return None

    except subprocess.TimeoutExpired:
        logger.error(f"  Demucs timed out for {track_name}")
        return None

    # Demucs outputs to: STEMS_DIR/htdemucs/{track_name}/vocals.wav etc.
    demucs_output = STEMS_DIR / "htdemucs" / track_name
    if not demucs_output.exists():
        # Sometimes uses the full filename with extension
        demucs_output = STEMS_DIR / "htdemucs" / audio_path.stem
        if not demucs_output.exists():
            # Try without model subfolder
            for candidate in STEMS_DIR.rglob("vocals.wav"):
                if track_name in str(candidate.parent):
                    demucs_output = candidate.parent
                    break

    if not demucs_output.exists():
        logger.error(f"  Stems not found after separation: expected {demucs_output}")
        return None

    elapsed = time.time() - start
    stems = list(demucs_output.glob("*.wav"))
    logger.info(f"  Done: {len(stems)} stems in {elapsed:.0f}s → {demucs_output}")

    return demucs_output


async def update_db(track_id: int, stems_dir: str):
    """Update the database with the stems directory path."""
    from analyzer.db import TrackDB
    import aiosqlite

    db = TrackDB()
    async with aiosqlite.connect(db.db_path) as conn:
        await conn.execute(
            "UPDATE tracks SET stems_dir = ?, has_stems = 1 WHERE id = ?",
            (stems_dir, track_id),
        )
        await conn.commit()


async def main(path: str | None = None, track_id: int | None = None):
    STEMS_DIR.mkdir(parents=True, exist_ok=True)

    from analyzer.db import TrackDB

    db = TrackDB()
    await db.init()

    if track_id:
        # Single track
        track = await db.get_track(track_id)
        if not track or not track.file_path:
            logger.error(f"Track {track_id} not found or has no file path")
            return
        result = separate_track(track.file_path)
        if result:
            await update_db(track_id, str(result))
        return

    # All tracks without stems
    tracks = await db.search(limit=200)
    unseparated = [t for t in tracks if not t.has_stems and t.file_path]

    if not unseparated:
        logger.info("All tracks already have stems!")
        return

    logger.info(f"Separating {len(unseparated)} tracks into stems...")
    logger.info(f"Output: {STEMS_DIR}")
    logger.info(f"This will take a while (1-3 min per track on CPU, ~30s on GPU)")
    logger.info("")

    success = 0
    for i, track in enumerate(unseparated, 1):
        logger.info(f"[{i}/{len(unseparated)}] {track.artist} - {track.title}")
        result = separate_track(track.file_path)
        if result:
            await update_db(track.id, str(result))
            success += 1

    logger.info(f"\nDone! {success}/{len(unseparated)} tracks separated.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Separate tracks into stems with Demucs")
    parser.add_argument("--path", help="Directory of audio files")
    parser.add_argument("--track-id", type=int, help="Single track ID from database")
    args = parser.parse_args()

    asyncio.run(main(path=args.path, track_id=args.track_id))
