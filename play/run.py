#!/usr/bin/env -S uv run
# /// script
# dependencies = []
# ///

import json
import sys
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote

# The shared module lives at the plugin root, one level above this tool.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import jellyfin

# Only these can be sent to the device as they are. Every other type is either
# a container (a Series, a Season, a folder) or something this tool was not
# built to choose from (music, photos), and playing those needs a decision
# about which of their children to play, which the caller has not made.
DIRECTLY_PLAYABLE_TYPES = ("Movie", "Episode")


def main() -> None:
    """Start a movie, an episode, or the next episode of a series on one allowed device."""
    params = json.load(sys.stdin)
    item_id = params.get("item_id")
    if not item_id:
        jellyfin.fail(
            "item_id is required. Run search first and pass the item_id it returned."
        )

    item = get_item(item_id)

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

    # The device is selected only once everything to be played is known, so
    # that the check that the TV is on and reachable sits right before the
    # command and the window for the session to change is as short as possible.
    session = jellyfin.select_target_session(params.get("device_id"))
    play(session["Id"], item)
    json.dump(
        {"device": session["DeviceName"], **jellyfin.describe_item(item)}, sys.stdout
    )


def get_item(item_id: str) -> dict[str, Any]:
    """Return the item as the configured user sees it, so its watch progress is that user's."""
    # The user is looked up outside the error handling below, which blames the
    # item id; a failed user lookup has nothing to do with the item.
    user_id = jellyfin.get_user_id()
    try:
        return jellyfin.request(
            "GET",
            f"/Items/{quote(item_id, safe='')}",
            {"userId": user_id},
        )
    except HTTPError as error:
        # Without this the caller would only get a bare "HTTP Error 404" with
        # no hint that the item_id is what is wrong, and that is the most
        # likely mistake: an id invented by the caller instead of one returned
        # by search.
        jellyfin.fail(
            f"Jellyfin returned HTTP {error.code} for item_id {item_id!r}. "
            "Run search first and pass the item_id it returned."
        )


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


def play(session_id: str, item: dict[str, Any]) -> None:
    """Tell the device to start the item now, resuming it from where the user stopped."""
    query = {"playCommand": "PlayNow", "itemIds": item["Id"]}

    position_ticks = resume_position_ticks(item)
    # Without progress the position is left out rather than sent as zero. The
    # server starts from the beginning either way, so there is no reason to
    # send a value.
    if position_ticks:
        query["startPositionTicks"] = str(position_ticks)

    jellyfin.request("POST", f"/Sessions/{session_id}/Playing", query)


def resume_position_ticks(item: dict[str, Any]) -> int:
    """Return how far into the item the user got, or 0 if they have not started it."""
    return (item.get("UserData") or {}).get("PlaybackPositionTicks") or 0


main()
