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

LATEST_LIMIT = 15


def main() -> None:
    """List the newest movies and series in the configured user's library."""
    items = jellyfin.request(
        "GET",
        "/Items/Latest",
        {
            "userId": jellyfin.get_user_id(),
            "limit": str(LATEST_LIMIT),
            "enableImages": "false",
            # Left out, the list also holds books, audio books and photos from
            # mixed libraries, which nobody is looking for when they ask what
            # was added to watch. Episodes grouped into their series is the
            # server's default and is what is wanted.
            "includeItemTypes": "Movie,Episode",
        },
    )
    json.dump({"items": [jellyfin.describe_item(item) for item in items]}, sys.stdout)


main()
