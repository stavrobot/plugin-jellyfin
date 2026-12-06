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


def main() -> None:
    """List the seasons of a series, or the episodes of one of its seasons."""
    params = json.load(sys.stdin)
    series_id = params.get("series_id")
    if not series_id:
        jellyfin.fail(
            "series_id is required. Run search first and pass the item_id of the series it returned."
        )
    # Season numbers are compared with None rather than with their truth, as
    # season 0 is where specials live and would otherwise be taken for "no season".
    season = params.get("season")

    episodes = get_episodes(series_id, season)
    if season is not None:
        output = {"results": [jellyfin.describe_item(episode) for episode in episodes]}
    else:
        output = {"seasons": count_episodes_per_season(episodes)}
    json.dump(output, sys.stdout)


def get_episodes(series_id: str, season: int | None) -> list[dict[str, Any]]:
    """Return the episodes of the series that are on disk, as the configured user sees them."""
    # The user is looked up outside the error handling below, which blames the
    # series id; a failed user lookup has nothing to do with the series.
    user_id = jellyfin.get_user_id()
    request_params = {
        "userId": user_id,
        # Jellyfin can list episodes it knows of from metadata but has no file
        # for. play cannot start those, so leaving them out here saves the
        # caller from picking one.
        "isMissing": "false",
        "enableImages": "false",
    }
    # Sent only when given: without it the server returns every episode of the
    # series, which is what the season overview is counted from.
    if season is not None:
        request_params["season"] = str(season)
    try:
        return jellyfin.request(
            "GET",
            f"/Shows/{quote(series_id, safe='')}/Episodes",
            request_params,
        )["Items"]
    except HTTPError as error:
        # Without this the caller would only get a bare "HTTP Error 404" with
        # no hint that the series_id is what is wrong, and that is the most
        # likely mistake: an id invented by the caller, or the item_id of an
        # episode or a movie instead of the series.
        jellyfin.fail(
            f"Jellyfin returned HTTP {error.code} for series_id {series_id!r}. "
            "It must be the item_id of a series: run search and pass the series' item_id."
        )


def count_episodes_per_season(episodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Count the episodes per season, in season order, from the series' episode list.

    This is counted here instead of asked from the server's season listing,
    because only episodes can be filtered to the ones on disk; a season listed
    by the server could count episodes that play cannot start.
    """
    # Keyed by season number, with None for episodes that have none. There is
    # no way to tell which season such an episode belongs to, so they share one
    # entry instead of being dropped.
    counts: dict[int | None, dict[str, Any]] = {}
    for episode in episodes:
        season_number = episode.get("ParentIndexNumber")
        season_entry = counts.setdefault(season_number, {"episode_count": 0})
        season_entry["episode_count"] += 1
        # A season's name is taken from its first episode that has one.
        if "name" not in season_entry and episode.get("SeasonName"):
            season_entry["name"] = episode["SeasonName"]

    # Numbered seasons come first, in rising order, and the entry for episodes
    # without a season number comes last, as its place cannot be known.
    ordered = sorted(
        counts, key=lambda season_number: (season_number is None, season_number)
    )
    return [
        {"season": season_number, **counts[season_number]}
        if season_number is not None
        else counts[season_number]
        for season_number in ordered
    ]


main()
