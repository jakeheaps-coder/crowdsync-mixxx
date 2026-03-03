#!/bin/bash
# CrowdSync DJ Control — send commands to the running brain
# Usage: ./scripts/dj_control.sh pause|resume|skip|stop

CMD="${1:-help}"

case "$CMD" in
    pause|resume|skip|stop)
        echo "{\"cmd\":\"$CMD\"}" > /tmp/crowdsync_cmd.json
        echo "Sent: $CMD"
        ;;
    *)
        echo "Usage: $0 {pause|resume|skip|stop}"
        echo "  pause  — Stop both decks immediately"
        echo "  resume — Resume playing on the active deck"
        echo "  skip   — Force transition to next track"
        echo "  stop   — Shut down the brain gracefully"
        ;;
esac
