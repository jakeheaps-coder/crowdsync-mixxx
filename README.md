# CrowdSync AI DJ

AI-powered DJ system that reads the crowd and mixes music in real time using Mixxx.

## Architecture

```
ai_dj/          — Python brain + Next.js UI
├── brain/      — Track selection, harmonic mixing, energy curves, DJ techniques
├── engine/     — Mixxx bridge, audio routing, transitions, MIDI control
├── analyzer/   — Library analysis, cue points, song structure
├── perception/ — Crowd sensing (audio, vision, Gemini Live)
├── sources/    — Music sources (local, Spotify, SoundCloud)
├── scripts/    — CLI tools (launch DJ, analyze library, download music)
├── api/        — FastAPI server
├── config/     — Presets, blocklists, event templates
└── ui/         — Next.js dashboard (deck display, crowd meter, overrides)

mixxx/          — Patched Mixxx with CrowdSync IPC
├── crowdsync.patch     — Apply to upstream Mixxx
└── coreservices.cpp    — Modified source file
```

## Quick Start

```bash
# 1. Clone and set up
git clone https://github.com/jakeheaps-coder/crowdsync-mixxx.git
cd crowdsync-mixxx/ai_dj
cp .env.template .env
uv venv && source .venv/bin/activate
uv pip install -e .

# 2. Patch and build Mixxx (see mixxx/README.md)

# 3. Launch
python scripts/crowdsync_dj.py
```
