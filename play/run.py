#!/usr/bin/env -S uv run
# /// script
# dependencies = []
# ///

import json
import sys
import time
from pathlib import Path
from typing import Any

# The shared module lives at the plugin root, one level above this tool.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import jellyfin

# Only these can be sent to the device as they are. Every other type is either
# a container (a Series, a Season, a folder) or something this tool was not
# built to choose from (music, photos), and playing those needs a decision
# about which of their children to play, which the caller has not made.
DIRECTLY_PLAYABLE_TYPES = ("Movie", "Episode")

# On the Jellyfin Android TV app 0.19.10, a PlayNow sent while a video is
# playing stops that video and does not start the new one. The app replaces
# its player screen, and the old screen's onStop() then closes the player it
# finds in its place, which is the new one. Sending Stop first and waiting
# until the TV reports nothing playing, then PlayNow, does start the new item.
# That is why play stops what is playing, and why it waits before it plays.
STOP_POLL_INTERVAL_SECONDS = 0.5
STOP_DEADLINE_SECONDS = 8

# How long to wait, after the TV reports nothing playing, before PlayNow is
# sent: the old player screen has to be gone first. This is a guess, not a
# delay measured on the device. It is believed that the screen closes in under
# a second; a longer wait only costs the user time, a shorter one risks the
# failure described above.
PLAYER_SETTLE_SECONDS = 2


def main() -> None:
    """Start a movie, an episode, or the next episode of a series on one allowed device."""
    params = json.load(sys.stdin)
    item_id = params.get("item_id")
    if not item_id:
        jellyfin.fail(
            "item_id is required. Run search first and pass the item_id it returned."
        )

    item = jellyfin.get_item(item_id)

    if item["Type"] == "Series":
        # The series id is never sent to the device: given a Series, the server
        # replaces it with every episode of the series in name order and plays
        # the first of them, so the episode to play has to be chosen here.
        item = next_episode(item)
    elif item["Type"] not in DIRECTLY_PLAYABLE_TYPES:
        jellyfin.fail(
            f"{item['Name']} is a {item['Type']}, which play cannot start. "
            "It only plays movies, episodes, and series; search for one of those and pass its item_id."
        )

    # A start_time is checked against the episode rather than the series, so
    # that it describes the episode the user will actually see.
    start_position_ticks = start_position(item, params.get("start_time"))

    # The device is selected only once everything to be played is known, so
    # that the check that the TV is on and reachable sits right before the
    # command and the window for the session to change is as short as possible.
    session = jellyfin.select_target_session(params.get("device_id"))
    stopped = None
    now_playing = session.get("NowPlayingItem")
    if now_playing:
        stopped = stopped_title(now_playing)
        session = stop_what_is_playing(session)
    play(session["Id"], item, start_position_ticks)
    result = {"device": session["DeviceName"], **jellyfin.describe_item(item)}
    # A start position is reported only when one was asked for. Without one, the
    # saved position in resume_position already says where playback starts.
    if start_position_ticks is not None:
        result["start_position"] = jellyfin.format_time(start_position_ticks)
    if stopped is not None:
        result["stopped"] = stopped
    json.dump(result, sys.stdout)


def stop_what_is_playing(session: dict[str, Any]) -> dict[str, Any]:
    """Stop the item playing on the session, and return the session once the TV reports nothing playing.

    The session is looked up again for every check, so that "nothing playing"
    is what the TV reports now rather than what it reported before the Stop.
    The lookup goes through select_target_session like every other device
    command, by the DeviceId of the session that was stopped, which keeps the
    PlayNow sent afterwards on the same device.

    A PlayNow is never sent by this function. When the TV still reports
    something playing at the deadline, the caller is told and the tool ends,
    because a PlayNow sent then would hit the Android TV bug described at the
    constants above and leave the TV with nothing playing.
    """
    jellyfin.request("POST", f"/Sessions/{session['Id']}/Playing/Stop")
    deadline = time.monotonic() + STOP_DEADLINE_SECONDS
    while True:
        session = jellyfin.select_target_session(session["DeviceId"])
        if not session.get("NowPlayingItem"):
            break
        if time.monotonic() >= deadline:
            jellyfin.fail(
                f"Stop was sent to {session['DeviceName']}, but after {STOP_DEADLINE_SECONDS} seconds "
                f"it still reports playing {stopped_title(session['NowPlayingItem'])}, "
                "so nothing new was started. Ask the user to stop playback on the TV and try again."
            )
        time.sleep(STOP_POLL_INTERVAL_SECONDS)
    time.sleep(PLAYER_SETTLE_SECONDS)
    return session


def stopped_title(now_playing: dict[str, Any]) -> str:
    """Name the item that was playing, with its series and episode numbers when it is an episode."""
    title = now_playing["Name"]
    season = now_playing.get("ParentIndexNumber")
    episode = now_playing.get("IndexNumber")
    if now_playing.get("SeriesName") and season is not None and episode is not None:
        title = (
            f"{now_playing['SeriesName']} season {season} episode {episode}: {title}"
        )
    return title


def next_episode(series: dict[str, Any]) -> dict[str, Any]:
    """Return the episode of the series that the user should watch next."""
    result = jellyfin.request(
        "GET",
        "/Shows/NextUp",
        {
            "seriesId": series["Id"],
            "userId": jellyfin.get_user_id(),
            # The default for this has changed between server versions. Set it
            # explicitly so that a half-watched episode is picked and resumed,
            # instead of the server skipping to the episode after it.
            "enableResumable": "true",
            "enableUserData": "true",
        },
    )
    episodes = result["Items"]
    if not episodes:
        jellyfin.fail(
            f"There is no next episode of {series['Name']} left to play: "
            "the user has watched every episode, or the series has none. "
            "To rewatch one, search for that episode and play it by its item_id."
        )
    return episodes[0]


def play(
    session_id: str, item: dict[str, Any], start_position_ticks: int | None
) -> None:
    """Tell the device to start the item now, from start_position_ticks or from where the user stopped.

    A start time of 0 is sent like any other. The user explicitly asked for the
    beginning, and a command without a position may be applied by the TV app
    with its own resume behaviour instead (unverified).
    """
    query = {"playCommand": "PlayNow", "itemIds": item["Id"]}

    has_start_time = start_position_ticks is not None
    if not has_start_time:
        start_position_ticks = resume_position_ticks(item)
    # Without progress the position is left out rather than sent as zero. The
    # server starts from the beginning either way, so there is no reason to
    # send a value.
    if has_start_time or start_position_ticks:
        query["startPositionTicks"] = str(start_position_ticks)
    jellyfin.request("POST", f"/Sessions/{session_id}/Playing", query)


def start_position(item: dict[str, Any], start_time: Any) -> int | None:
    """Return where in the item playback should start, or None to use the saved position."""
    if start_time is None:
        return None
    position_ticks = jellyfin.parse_time(start_time, "start_time")

    run_time_ticks = item.get("RunTimeTicks") or 0
    # Some items, such as live streams, have no run time. There is nothing to
    # check the position against then, so it is sent as it is.
    if run_time_ticks and position_ticks >= run_time_ticks:
        jellyfin.fail(
            f"start_time {jellyfin.format_time(position_ticks)} is at or past the end of {item['Name']}, "
            f"which runs for {jellyfin.format_time(run_time_ticks)}. "
            "Pass an earlier start_time, or leave it out to resume from the saved position."
        )
    return position_ticks


def resume_position_ticks(item: dict[str, Any]) -> int:
    """Return how far into the item the user got, or 0 if they have not started it."""
    return (item.get("UserData") or {}).get("PlaybackPositionTicks") or 0


main()
