#!/usr/bin/env -S uv run
# /// script
# dependencies = []
# ///

import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

# The shared module lives at the plugin root, one level above this tool.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import jellyfin

# Only these can be marked, because for them "watched" means what a person
# expects: one film, one episode, or a season or a series together with all of
# its episodes. Every other type is either a container that holds unrelated
# titles (a library folder, a box set) or something whose played state does not
# mean "watched" (a song, a photo). Allowing them would let one call change
# the played state of a whole library.
MARKABLE_TYPES = ("Movie", "Episode", "Season", "Series")


def main() -> None:
    """Mark a movie, an episode, a season, or a series as watched or unwatched for the user."""
    params = json.load(sys.stdin)

    # Every parameter is checked before anything is sent to the server. The
    # plugin runner only checks that a value has the type the manifest
    # declares, and it does not check that a parameter is present at all.
    item_id = params.get("item_id")
    if not item_id:
        jellyfin.fail(
            "item_id is required. Run search first and pass the item_id it returned."
        )
    watched = params.get("watched")
    if not isinstance(watched, bool):
        jellyfin.fail(
            f"watched is required and must be true or false, not {watched!r}. "
            "Pass true to mark the item as watched, false to mark it as unwatched."
        )
    season = params.get("season")
    # True and False are instances of int, so they are refused separately.
    if isinstance(season, bool) or not isinstance(season, int | None):
        jellyfin.fail(
            f"season must be a season number, not {season!r}. "
            "Pass it only when item_id is a series."
        )

    user_id = jellyfin.get_user_id()
    item = jellyfin.get_item(item_id)

    if season is not None:
        # The series id is never sent to be marked: given a season number, the
        # series is replaced here by that season, so that only its episodes are
        # affected instead of every episode of the series.
        item = find_season(item, season, user_id)
    if item["Type"] not in MARKABLE_TYPES:
        jellyfin.fail(
            f"{item['Name']} is a {item['Type']}, which set_watched cannot mark. "
            "It only marks movies, episodes, seasons, and series; "
            "search for one of those and pass its item_id."
        )

    set_watched(item["Id"], watched, user_id)
    described = jellyfin.describe_item(item)
    # The item was read before the change, so its resume position describes the
    # state the user has just asked to leave behind: marking a half-watched
    # film as watched would report how far into it they got, next to
    # "watched": true. The item is not read again just for that one field;
    # the field is left out instead.
    described.pop("resume_position", None)
    json.dump({**described, "watched": watched}, sys.stdout)


def find_season(series: dict[str, Any], season: int, user_id: str) -> dict[str, Any]:
    """Return the season of the series that has the given number, or fail listing the numbers that exist."""
    if series["Type"] != "Series":
        jellyfin.fail(
            f"season is given, so item_id must be a series, but {series['Name']} is a {series['Type']}. "
            "Run search first and pass the item_id of the series."
        )

    result = jellyfin.request(
        "GET",
        f"/Shows/{quote(series['Id'], safe='')}/Seasons",
        {"userId": user_id},
    )
    seasons = result["Items"]
    for candidate in seasons:
        if candidate.get("IndexNumber") == season:
            return candidate

    # The numbers are listed so that the caller can correct itself without
    # another tool call. Seasons without a number, such as specials on some
    # servers, cannot be asked for by number, so they are left out.
    numbers = sorted(
        candidate["IndexNumber"]
        for candidate in seasons
        if candidate.get("IndexNumber") is not None
    )
    listing = ", ".join(str(number) for number in numbers) or "none are numbered"
    jellyfin.fail(
        f"{series['Name']} has no season {season}. Its seasons are: {listing}. "
        "Pass one of those as season."
    )


def set_watched(item_id: str, watched: bool, user_id: str) -> None:
    """Tell the server that the user has or has not watched the item."""
    # The userId is passed explicitly on every call. The requests here are made
    # with an API key, which belongs to no user, so without it the server would
    # have nobody to mark the item for.
    #
    # A Season or Series is sent as it is: the server marks every episode of
    # it itself, so there is no loop over episodes here that could mark only
    # some of them before failing.
    #
    # The server also applies the change to any "additional users" attached to
    # the session that makes the request. With an API key that session is the
    # key's own internal session, not a device, and a user is attached to a
    # session only by an explicit POST /Sessions/{id}/User/{userId}, which
    # nothing in this plugin sends. That someone with server access could
    # attach other users to that session is an accepted risk, and it is not
    # checked.
    jellyfin.request(
        "POST" if watched else "DELETE",
        f"/UserPlayedItems/{quote(item_id, safe='')}",
        {"userId": user_id},
    )


main()
