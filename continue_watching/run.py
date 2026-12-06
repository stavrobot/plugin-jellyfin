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

LIST_LIMIT = 12


def main() -> None:
    """List the configured user's partly watched titles and next episodes."""
    user_id = jellyfin.get_user_id()
    # Nothing here shows images or total counts, and leaving them out makes the
    # server's answer much smaller.
    in_progress = jellyfin.request(
        "GET",
        "/UserItems/Resume",
        {
            "userId": user_id,
            "limit": str(LIST_LIMIT),
            "enableImages": "false",
            "enableTotalRecordCount": "false",
            # Without a media type the list also holds audio books and music
            # the user is halfway through, which nobody is looking for when
            # they ask what they were watching.
            "mediaTypes": "Video",
        },
    )["Items"]
    next_up = jellyfin.request(
        "GET",
        "/Shows/NextUp",
        {
            "userId": user_id,
            "limit": str(LIST_LIMIT),
            "enableImages": "false",
            "enableTotalRecordCount": "false",
            # The server's default for this has changed between versions. Asking
            # for no resumable episodes keeps an episode that was started out of
            # next_up, where it would be listed a second time without a position,
            # and in in_progress, where its position is shown.
            "enableResumable": "false",
        },
    )["Items"]
    json.dump(
        {
            "in_progress": [jellyfin.describe_item(item) for item in in_progress],
            "next_up": [jellyfin.describe_item(item) for item in next_up],
        },
        sys.stdout,
    )


main()
