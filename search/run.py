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

SEARCH_LIMIT = 10


def main() -> None:
    """Search the configured user's library for movies, series and episodes."""
    query = json.load(sys.stdin).get("query")
    if not query or not query.strip():
        jellyfin.fail(
            "Pass a query: the title of a movie or series, or an episode title."
        )
    hints = jellyfin.request(
        "GET",
        "/Search/Hints",
        {
            "searchTerm": query.strip(),
            "userId": jellyfin.get_user_id(),
            # Left out, the search would also return the people, studios and
            # genres that share the title, which cannot be played.
            "includeItemTypes": "Movie,Series,Episode",
            "limit": str(SEARCH_LIMIT),
        },
    )["SearchHints"]
    json.dump(
        {
            # Search hints name the series of an episode under "Series" instead
            # of the "SeriesName" of full items, so rename it for describe_item.
            "results": [
                jellyfin.describe_item({**hint, "SeriesName": hint.get("Series")})
                for hint in hints
            ],
        },
        sys.stdout,
    )


main()
