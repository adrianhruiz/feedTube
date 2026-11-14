# FeedTube

Follow YouTube channels and download their uploads at the best available quality with
[yt-dlp](https://github.com/yt-dlp/yt-dlp), from a terminal UI.

## Install / run

```bash
uv run feedtube          # open the TUI (requires ffmpeg for merging)
uv tool install .        # optional: install the `feedtube` command globally
```

On first start it asks for a download folder. Every channel is saved to `<folder>/<channel name>/`.

Files are named `YYYY-MM-DD - <title> [<id>].mkv` using the publish date (the air date for
streams). The file's modification time is also set to that date, and the date, channel,
description and chapters are embedded in the `.mkv`, so a video's age is visible however it is
sorted or renamed.

## How it works

Each channel has a set of **subscribed feeds** — `videos`, `streams` and/or `shorts`:

- **Subscribed** (one or more feeds checked): every time FeedTube starts it scans those feeds,
  queues anything new since the channel was added, downloads it, sends a desktop notification
  when the queue finishes (and asks Jellyfin to rescan its libraries, if configured) and records today's date as the last sync.
- **Manual** (no feed checked): the channel is just saved. Open it with `Enter`, page through
  any feed and pick what to download.

**Podcast channels**: check "Save as podcast" when adding or editing a channel and it follows the
same procedure, but each video is saved as best-quality MP3 audio (with the thumbnail as cover
art) in `<podcast folder>/<channel name>/`. The podcast folder is asked for the first time you
need it and can be changed with `p`.

When adding a channel you can also download its **existing back catalog**. Without that, only
uploads published after the channel was added are downloaded. New uploads are detected by video
ID, so nothing is downloaded twice (`~/.local/share/feedtube/archive.txt`). Streams that are
still live or scheduled are skipped and picked up on a later scan once they have finished.
Members-only videos are hidden and never downloaded. Titles are always requested in Spanish, so
YouTube's automatic translations do not leak into the list or the file names.

Downloads run one at a time, in queue order. This holds even across processes: if the TUI and
`feedtube sync` run at the same time, they take turns.

**Direct links**: paste any video or playlist URL (`l` in the TUI, or `feedtube download <url>`)
to download it once without subscribing. A video goes to `<folder>/<channel name>/` and a playlist
to `<folder>/<channel name>/<playlist title>/`. If the channel is already saved, its folder and
format (video or podcast MP3) are reused. A `watch?v=…&list=…` URL downloads just that video; use
the `playlist?list=…` URL for the whole playlist.

**Music**: check "Save as music" in the link dialog (or `feedtube download <url> --music`) to save
an album or a loose song into the music folder, laid out like a regular music library:

```
<music folder>/<artist>/<album>/NN. <title>.mp3     # a playlist is an album, numbered in playlist order
<music folder>/<artist>/Singles/<title>.mp3         # a single video is a loose song
```

The artist defaults to the channel (without YouTube Music's ` - Topic`) and the album to the playlist
title (without `Album - `); the TUI lets you edit both before downloading, the command line takes
`--artist` and `--album`. `:` in folder names is written as ` -` (`Zelda: OoT` → `Zelda - OoT`).
Songs are 320 kbps MP3 with the thumbnail cropped square as cover art and tagged with title, artist,
album, album artist, track number (`5/87`) and year. Music has its own archive
(`~/.local/share/feedtube/music-archive.txt`), so a video already saved as video can still be saved as music.

The music folder (`m`, or `feedtube music-folder`) can be local or an **SSH destination** such as
`user@host:/srv/musica`. Each song is then downloaded to `~/.cache/feedtube/music/`, copied over SSH
(only `ssh` is needed on the server, no rsync; key-based login is required since FeedTube never asks
for a password) and recorded as saved only after the upload succeeds. If the server is unreachable the
song is reported as failed; downloading the link again retries it.

**Navidrome**: set the server with `n` (or `feedtube navidrome <url> <user>`, which asks the password hidden, e.g.
`http://host/musica` when Navidrome runs under a base URL) and FeedTube asks it to scan for new music
whenever new songs were saved. Scanning needs a Navidrome admin user. The password is stored in
`config.json` (readable only by you, like the Jellyfin API key). Requests carry a salted token instead of
the password, but over plain `http` that token is visible to the network, so use HTTPS or a trusted network
such as a VPN/Tailscale address.

## Keys

Main screen: `a` add · `Enter` browse · `e` edit feeds · `l` download a link · `x` remove · `s` scan now ·
`b` download the back catalog of the subscribed feeds · `o` download folder ·
`p` podcast folder · `m` music folder · `j` Jellyfin server (URL + API key) · `n` Navidrome server · `q` quit

Browser: `1`/`2`/`3` videos/streams/shorts · `Space` select · `A` select all ·
`d`/`Enter` download selected (or the current row) · `D` download the whole feed ·
`m` load more (also loads when scrolling to the bottom) · `Esc` back.
Downloaded videos are shown struck through with a ✓.

## Command line

```bash
feedtube add https://www.youtube.com/@channel/streams       # subscribe to the feed in the URL
feedtube add https://www.youtube.com/@channel --feeds videos,streams --backfill
feedtube add https://www.youtube.com/@channel --feeds ""     # manual only
feedtube add https://www.youtube.com/@channel --podcast      # save as MP3 in the podcast folder
feedtube list
feedtube download https://www.youtube.com/watch?v=<id>           # one video, no subscription
feedtube download https://www.youtube.com/playlist?list=<id>     # a whole playlist
feedtube download https://www.youtube.com/playlist?list=<id> --music --artist "Nintendo"   # an album
feedtube download https://www.youtube.com/watch?v=<id> --music  # a loose song (Singles)
feedtube folder ~/Videos/FeedTube
feedtube podcast-folder ~/Music/Podcasts
feedtube music-folder user@host:/srv/musica              # or a local path like ~/Music
feedtube jellyfin http://localhost:8096 <api-key>          # refresh Jellyfin after downloads
feedtube navidrome http://host/musica <user>               # rescan Navidrome after music (asks the password)
feedtube sync        # headless scan + download, handy for cron or a systemd timer
```

Config lives in `~/.config/feedtube/config.json` (`scan_limit` = how many recent videos per feed
each scan checks, `notify` = desktop notifications).

## Development

```bash
uv run pytest
```
