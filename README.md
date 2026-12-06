# plugin-jellyfin

A Stavrobot plugin for Jellyfin. Ask Stavrobot to play a show or movie on your TV, and it resumes from where you stopped. It can also start from a time you give, tell you what you were watching and what is new in your library, pause, resume, stop or jump within playback, and mark a movie, an episode, a season or a whole series as watched or unwatched.

## Before you install

- A Jellyfin server and a Jellyfin user account.
- A Jellyfin API key. An administrator creates one in the Jellyfin dashboard, under Administration, API Keys.
- A Jellyfin app on your TV that accepts remote control. The official Jellyfin Android TV app works. Some third-party apps show messages but ignore play commands.

## Install

Tell Stavrobot to install `https://github.com/stavrobot/plugin-jellyfin`.

## Configuration

- `server_url`: the URL of your Jellyfin server, for example `https://jellyfin.example.com`.
- `api_key`: the Jellyfin API key.
- `user`: your Jellyfin username. The plugin uses this user's library, watch progress and devices.
- `device_ids`: the DeviceIds of the devices the plugin may control, separated by commas. Usually this is one TV. Leave it empty at first, then set it as shown below.

### Finding your TV's DeviceId

1. Open the Jellyfin app on the TV.
2. Ask Stavrobot to list your Jellyfin devices.
3. Find the TV's entry that supports remote control. One TV can show more than one entry with the same name, so check the client name and the remote control flag.
4. Tell Stavrobot to set `device_ids` to that DeviceId.

The DeviceId usually changes when you reinstall the app on the TV. If that happens, do these steps again.

## Safety

A Jellyfin API key works for the whole server. On a shared server it can reach every user's devices. This plugin sends commands only to a session that meets all of these conditions:

- It belongs to the configured user.
- Its DeviceId is in `device_ids`.
- It supports remote control.

If no session meets them, the plugin sends nothing. If more than one session meets them, the plugin asks which one to use. While `device_ids` is empty, the plugin controls no devices.

## Tools

- `search`: finds movies, series and episodes in your library by title. Each item matches on its own title, so a series search finds the series, not its episodes.
- `episodes`: lists the seasons of a series, or the episodes of one season, so you can pick an episode by its number.
- `continue_watching`: lists what you started and did not finish, and the next episode of each series you watch.
- `latest`: lists what was recently added to your library.
- `play`: starts a movie, an episode or a series on the TV. It stops anything already playing first. For a series, it plays your next episode. It starts from your saved position, or from a time you give, such as 30 minutes in. The Jellyfin app must be open on the TV.
- `control`: pauses, resumes or stops playback on the TV, or jumps to a time you give in what is playing.
- `set_watched`: marks a movie, an episode, a season or a series as watched or unwatched for you. It sends no commands to any device.
- `list_devices`: lists your open Jellyfin sessions and their DeviceIds. It only reads, and it sends nothing to any device.
