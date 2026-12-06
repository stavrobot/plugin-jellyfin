#!/usr/bin/env -S uv run
# /// script
# dependencies = []
# ///

import json
import sys
from pathlib import Path
from typing import Any

# The shared module lives at the plugin root, one level above this tool.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import jellyfin

# The command the assistant sends, mapped to the last part of the server route
# that carries it out. The names are kept apart like this because Jellyfin's
# own name for resuming is "Unpause", which the assistant would have no reason
# to guess.
COMMAND_ROUTES = {"pause": "Pause", "resume": "Unpause", "stop": "Stop", "seek": "Seek"}


def main() -> None:
    """Pause, resume, stop, or seek within whatever is playing on one allowed device."""
    params = json.load(sys.stdin)
    command = params.get("command")
    if command not in COMMAND_ROUTES:
        jellyfin.fail(
            f"command {command!r} is not one of {', '.join(COMMAND_ROUTES)}. "
            "control only pauses, resumes, stops, or seeks to a position."
        )

    position = params.get("position")
    if command == "seek" and position is None:
        jellyfin.fail(
            "seek needs a position: the exact time to jump to, "
            "written as minutes:seconds (30:00) or hours:minutes:seconds (1:05:00)."
        )
    # pause, resume and stop acting on a position would be a silent mistake:
    # the position would be ignored and the caller would believe a seek happened.
    if command != "seek" and position is not None:
        jellyfin.fail(
            f"{command} does not take a position. Only seek does; leave position out."
        )

    # The position is parsed before any device is involved, so a malformed one
    # fails without a request to the server.
    position_ticks = (
        jellyfin.parse_time(position, "position") if command == "seek" else None
    )

    session = jellyfin.select_target_session(params.get("device_id"))
    if command == "seek":
        seek(session, position_ticks)
    else:
        jellyfin.request(
            "POST", f"/Sessions/{session['Id']}/Playing/{COMMAND_ROUTES[command]}"
        )

    result = {"command": command}
    if position_ticks is not None:
        result["position"] = jellyfin.format_time(position_ticks)
    json.dump(result, sys.stdout)


def seek(session: dict[str, Any], position_ticks: int) -> None:
    """Jump to position_ticks in the item the session is playing."""
    now_playing = session.get("NowPlayingItem")
    if not now_playing:
        jellyfin.fail(
            f"Nothing is playing on {session['DeviceName']}, so there is nothing to seek in. "
            "Use play to start a title first."
        )

    run_time_ticks = now_playing.get("RunTimeTicks") or 0
    # Some items, such as live streams, have no run time. There is nothing to
    # check the position against then, so it is sent as it is.
    if run_time_ticks and position_ticks >= run_time_ticks:
        jellyfin.fail(
            f"position {jellyfin.format_time(position_ticks)} is at or past the end of "
            f"{now_playing['Name']}, which runs for {jellyfin.format_time(run_time_ticks)}. "
            "Pass an earlier position."
        )
    jellyfin.request(
        "POST",
        f"/Sessions/{session['Id']}/Playing/{COMMAND_ROUTES['seek']}",
        {"seekPositionTicks": str(position_ticks)},
    )


main()
