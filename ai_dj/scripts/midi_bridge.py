#!/usr/bin/env python3
"""Persistent MIDI bridge process for CrowdSync → Mixxx communication.

This process:
1. Opens a virtual MIDI port called "CrowdSync AI DJ"
2. Watches /tmp/crowdsync_midi_cmd.json for commands
3. Sends MIDI messages to Mixxx
4. Stays alive until killed

IMPORTANT: This process must be running BEFORE Mixxx launches.
Mixxx only scans for MIDI devices at startup.
"""

import json
import os
import time
import rtmidi

CMD_FILE = "/tmp/crowdsync_midi_cmd.json"
PORT_NAME = "CrowdSync AI DJ"

def main():
    if os.path.exists(CMD_FILE):
        os.remove(CMD_FILE)

    midiout = rtmidi.MidiOut()
    midiout.open_virtual_port(PORT_NAME)
    print(f"MIDI bridge running: {PORT_NAME} (PID {os.getpid()})", flush=True)
    print(f"Watching: {CMD_FILE}", flush=True)

    try:
        while True:
            if os.path.exists(CMD_FILE):
                try:
                    with open(CMD_FILE, "r") as f:
                        cmds = json.load(f)
                    os.remove(CMD_FILE)

                    for cmd in cmds:
                        msg = cmd.get("msg", [])
                        if msg:
                            midiout.send_message(msg)
                            delay = cmd.get("delay", 0.05)
                            if delay > 0:
                                time.sleep(delay)
                except Exception as e:
                    print(f"Error: {e}", flush=True)

            time.sleep(0.02)  # 50Hz polling
    except KeyboardInterrupt:
        pass
    finally:
        midiout.close_port()
        print("MIDI bridge stopped", flush=True)


if __name__ == "__main__":
    main()
