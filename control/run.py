#!/usr/bin/env -S uv run
# /// script
# dependencies = []
# ///

import json
import sys
from pathlib import Path

# The shared module lives at the plugin root, one level above this tool.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import jellyfin

# The command the assistant sends, mapped to the last part of the server route
# that carries it out. The names are kept apart like this because Jellyfin's
# own name for resuming is "Unpause", which the assistant would have no reason
# to guess.
COMMAND_ROUTES = {"pause": "Pause", "resume": "Unpause", "stop": "Stop"}


def main() -> None:
    """Pause, resume, or stop whatever is playing on one allowed device."""
    params = json.load(sys.stdin)
    command = params.get("command")
    if command not in COMMAND_ROUTES:
        jellyfin.fail(
            f"command {command!r} is not one of {', '.join(COMMAND_ROUTES)}. "
            "control only pauses, resumes, or stops playback."
        )

    session = jellyfin.select_target_session(params.get("device_id"))
    jellyfin.request(
        "POST", f"/Sessions/{session['Id']}/Playing/{COMMAND_ROUTES[command]}"
    )
    json.dump({"command": command}, sys.stdout)


main()
