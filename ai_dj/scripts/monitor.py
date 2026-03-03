#!/usr/bin/env python3
"""Monitor the DJ state — shows what's playing and transitions."""
import json, time, urllib.request

URL = "http://localhost:8000/api/state"

for _ in range(30):
    try:
        with urllib.request.urlopen(URL) as r:
            d = json.loads(r.read())
        m = d["mixer"]
        a, b = m["deck_a"], m["deck_b"]
        t = "MIX" if d["is_transitioning"] else "   "
        phase = d["timeline"]["current_phase"] or "?"

        def info(dk):
            if dk["state"] == "empty":
                return "empty"
            title = dk["title"][:30].replace("(Official Video)", "").replace("(Official Music Video)", "").strip()
            return f"{title} rem={round(dk['remaining_sec'])}s"

        print(f"[{t}] A:{info(a):40s} | B:{info(b):40s} | CF={m['crossfader']:.2f} | {phase}")
    except Exception as e:
        print(f"err: {e}")
    time.sleep(4)
