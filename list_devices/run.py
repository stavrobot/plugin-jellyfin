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


def main() -> None:
    """List the configured user's sessions with the details needed to pick a device."""
    user_id = jellyfin.get_user_id()
    allowed_device_ids = jellyfin.get_device_ids()
    devices = [
        {
            "device_name": session.get("DeviceName"),
            "client": session.get("Client"),
            "version": session.get("ApplicationVersion"),
            "device_id": session.get("DeviceId"),
            "supports_remote_control": session.get("SupportsRemoteControl"),
            "allowed": session.get("DeviceId") in allowed_device_ids,
            "now_playing": (session.get("NowPlayingItem") or {}).get("Name"),
        }
        for session in jellyfin.request("GET", "/Sessions")
        if session["UserId"] == user_id
    ]
    json.dump({"devices": devices}, sys.stdout)


main()
