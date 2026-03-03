# CrowdSync — Mixxx IPC Bridge

Custom patch for [Mixxx](https://github.com/mixxxdj/mixxx) that adds file-based IPC, enabling the CrowdSync AI brain to control Mixxx in real time.

## What it does

Two IPC channels added to `src/coreservices.cpp`:

### Track Loading (Python → Mixxx)
Polls `/tmp/crowdsync_load.json` every 100ms. Drop a JSON file to load a track:
```json
{"deck": 1, "path": "/path/to/track.mp3"}
```

### State Readback (Mixxx → Python)
Writes full mixer state to `/tmp/crowdsync_state.json` every 200ms:
- Per-deck: playing, position, duration, BPM, key, volume, EQ, hotcues, loops, track metadata
- Master: crossfader, volume, VU meters, peak indicators
- Effects: 3 effect units with per-deck enable
- Samplers: 2 samplers with play state and volume

## Applying the patch

```bash
git clone https://github.com/mixxxdj/mixxx.git
cd mixxx
git apply /path/to/crowdsync.patch
```

## Building

Follow the standard [Mixxx build instructions](https://github.com/mixxxdj/mixxx/wiki/Compiling-On-macOS) after applying the patch.

## Based on

Mixxx `main` branch (commit `8837b44` — Merge pull request #13761).
