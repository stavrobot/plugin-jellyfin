"""Shared Jellyfin client for the plugin's tools.

The API key is server-wide and the server is shared, so on its own it grants
access to every user and every device. Each tool therefore narrows what it
reads to the configured user, and anything that sends a command to a device
must go through select_target_session(), which only ever returns a session that
belongs to that user, is in the configured device_ids, and supports remote
control. There is deliberately no other way to obtain a session here.
"""

from http.client import HTTPResponse
import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

# Resolved from this file rather than from the working directory, so the module
# keeps working no matter where a tool is started from.
CONFIG_PATH = Path(__file__).resolve().parent / "config.json"

# The plugin runner kills tools after 30 seconds. Failing sooner than that
# turns an unreachable server into a clear timeout error instead of a kill.
REQUEST_TIMEOUT_SECONDS = 10

_user_id: str | None = None


def fail(message: str) -> None:
    """Exit with a message on stderr, which the plugin runner returns as the error."""
    sys.exit(message)


def load_config() -> dict[str, Any]:
    return json.loads(CONFIG_PATH.read_text())


class RefuseRedirects(HTTPRedirectHandler):
    """Refuse every redirect instead of following it.

    urllib forwards the Authorization header to the address a redirect points
    to, and that address can be any server. Following one would hand the API
    key, which works for the whole server, to whoever answers there.
    """

    def redirect_request(
        self,
        req: Request,
        fp: HTTPResponse,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> Request | None:
        target = urlsplit(newurl)
        fail(
            f"Jellyfin at {req.full_url} redirected to {newurl} instead of answering. "
            "Set server_url in the plugin configuration to the server's final address, "
            f"{target.scheme}://{target.netloc}."
        )


_open_without_redirects = build_opener(RefuseRedirects).open


def request(method: str, path: str, params: dict[str, str] | None = None) -> Any:
    """Send a request to the Jellyfin server and return the decoded JSON body.

    The API key travels only in the Authorization header, so it never appears
    in a URL that an error message could echo. A bodyless response yields None.

    Redirects are refused, see RefuseRedirects.
    """
    config = load_config()
    url = config["server_url"].rstrip("/") + path
    if params:
        url += "?" + urlencode(params)
    http_request = Request(
        url,
        method=method,
        headers={"Authorization": f'MediaBrowser Token="{config["api_key"]}"'},
    )
    with _open_without_redirects(
        http_request, timeout=REQUEST_TIMEOUT_SECONDS
    ) as response:
        body = response.read()
    return json.loads(body) if body else None


def get_user_id() -> str:
    """Return the id of the configured user, looking it up once per process."""
    global _user_id
    if _user_id is None:
        user_name = load_config()["user"]
        matches = [
            user
            for user in request("GET", "/Users")
            if user["Name"].casefold() == user_name.casefold()
        ]
        if not matches:
            fail(
                f"The Jellyfin server has no user named {user_name!r}. Check the user setting in the plugin configuration."
            )
        # Names are matched without case, so two users that differ only in
        # case would both match. Guessing between them could act on the wrong
        # person's library, so refuse instead.
        if len(matches) > 1:
            fail(
                f"The Jellyfin server has more than one user named {user_name!r}; the user setting must be unambiguous."
            )
        _user_id = matches[0]["Id"]
    return _user_id


def get_device_ids() -> list[str]:
    """Return the configured DeviceIds that are allowed to receive commands."""
    raw = load_config().get("device_ids", "")
    return [device_id.strip() for device_id in raw.split(",") if device_id.strip()]


def describe_session(session: dict[str, Any]) -> str:
    """Describe a session by the details that tell one device from another."""
    return (
        f"{session.get('DeviceName')} (client {session.get('Client')} "
        f"{session.get('ApplicationVersion')}, DeviceId {session.get('DeviceId')})"
    )


def select_target_session(device_id: str | None) -> dict[str, Any]:
    """Return the one session a command may be sent to.

    device_id is an optional DeviceId the caller got from list_devices. Without
    it, exactly one of the user's allowed and controllable sessions must exist,
    otherwise the caller has to ask the user which device to use.

    Device names are not unique: one TV can show several sessions with the same
    name and different DeviceIds, which is why devices are only ever matched by
    DeviceId.
    """
    allowed_device_ids = get_device_ids()
    if not allowed_device_ids:
        fail(
            "device_ids is not set in the plugin configuration, so no device is allowed to receive commands. "
            "Run list_devices, ask the user which devices may be controlled, "
            "then set device_ids to their DeviceIds, comma-separated."
        )
    if device_id is not None and device_id not in allowed_device_ids:
        fail(
            f"DeviceId {device_id!r} is not in the plugin's device_ids setting, so it is not allowed to receive commands."
        )

    user_id = get_user_id()
    # /Sessions is called without controllableByUserId on purpose: the API key
    # is server-wide, so that filter would still return other users' sessions.
    # Filtering on UserId here is what keeps commands on the configured user's
    # devices.
    candidates = [
        session
        for session in request("GET", "/Sessions")
        if session["UserId"] == user_id
        and session["DeviceId"] in allowed_device_ids
        and session["SupportsRemoteControl"] is True
    ]

    if device_id is not None:
        candidates = [
            session for session in candidates if session["DeviceId"] == device_id
        ]

    if not candidates:
        fail(
            "No session on an allowed device supports remote control right now. "
            "The Jellyfin app must be open on the TV."
        )
    if len(candidates) > 1:
        listing = "\n".join(f"- {describe_session(session)}" for session in candidates)
        fail(
            "More than one allowed device can be controlled, so the user has to choose which one to use. "
            f"Ask the user which device they mean, then pass its DeviceId as device_id.\n{listing}"
        )
    return candidates[0]


TICKS_PER_SECOND = 10_000_000


def format_duration(ticks: int) -> str:
    """Cut a tick count down to whole minutes, or to whole seconds when under a minute.

    Minutes are the unit people talk about media in, and an exact position such
    as 41:23 reads like a precision the assistant cannot act on. The count is
    cut rather than rounded, so a position is never reported as further than
    it is and "1 h 0 min" never stands for a time just under the hour.
    """
    seconds = ticks // TICKS_PER_SECOND
    if seconds < 60:
        return f"{seconds} s"
    hours, minutes = divmod(seconds // 60, 60)
    if hours:
        return f"{hours} h {minutes} min"
    return f"{minutes} min"


def describe_item(item: dict[str, Any]) -> dict[str, Any]:
    """Reduce a Jellyfin item to the fields that identify it and show how far into it the user got.

    The full item has several hundred fields, which would fill the assistant's
    context with image tags and codec details, so only fields that help choose
    what to watch are kept, and absent ones are left out.
    """
    summary = {
        "item_id": item["Id"],
        "name": item["Name"],
        "type": item["Type"],
    }
    if item.get("ProductionYear"):
        summary["year"] = item["ProductionYear"]
    if item["Type"] == "Episode":
        summary["series_name"] = item.get("SeriesName")
        if item.get("ParentIndexNumber") is not None:
            summary["season"] = item["ParentIndexNumber"]
        if item.get("IndexNumber") is not None:
            summary["episode"] = item["IndexNumber"]
    position = item.get("UserData", {}).get("PlaybackPositionTicks") or 0
    if position > 0:
        resume_position = format_duration(position)
        run_time = item.get("RunTimeTicks") or 0
        if run_time > 0:
            percent = round(position / run_time * 100)
            resume_position += f" of {format_duration(run_time)} ({percent}%)"
        summary["resume_position"] = resume_position
    return summary
