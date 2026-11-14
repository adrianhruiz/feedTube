# Feature: Music

Save YouTube albums (playlists) and loose songs as tagged MP3 into a music folder that can be local or a remote SSH
destination (the Steam Deck: `groveh@192.168.1.70:/srv/musica`). Branch: `feat/music`.

## Specs

- S1 — "al igual que tenemos el feature Podcast, tener el feature Music que nos permita guardar musica en la carpeta que le digamos." A music folder is configured like the podcast folder (`feedtube music-folder [path]`, TUI key `m`), asked for the first time it is needed.
- S2 — "Me gustaria poder tener la opcion de que fuera a un servidor, por ejemplo, yo tengo mi steamdeck en red y la musica la ugardo en /srv/musica". The music folder may be `user@host:/path`; files are downloaded to a local staging folder, uploaded over SSH (the Deck has no rsync) and only recorded as downloaded after a successful upload.
- S3 — "Chequea el formato que uso en esa carpeta". Observed format: `<album artist>/<album>/NN. <title>.mp3`, album folder with `:` written as ` -` (`The Legend of Zelda - Ocarina of Time`), MP3 320 kbps 44.1 kHz, embedded square cover, tags artist/title/album/album_artist/date/track. Music downloads reproduce it (track number zero-padded to 2 digits, 3 when the album has 100+ tracks; cover cropped square).
- S4 — Decision "Links de álbum/playlist": music comes from pasted links (`l` with "Save as music", `feedtube download <url> --music`), not from subscribed channels.
- S5 — Decision "Automático + confirmar": artist defaults to the channel name without " - Topic", album to the playlist title without a leading "Album - "; the TUI shows both for editing before downloading; the CLI accepts `--artist` and `--album`.
- S6 — Decision "scp integrado (Recomendado)": FeedTube uploads each file itself over SSH (BatchMode, keys only); if the host is unreachable the song is reported failed and not archived, so downloading the link again retries it.
- S7 — "tambien pueden haber cancioens sueltas". A single-video link saved as music goes to `<artist>/Singles/<title>.mp3` (no track number) unless another album is given.
- S8 — Decision "Que FeedTube lo reescanee solo" (user: "actualiza navidrome porfa"): after music is saved, FeedTube asks Navidrome (Subsonic `startScan`, configured with `feedtube navidrome <url> <user> <password>` / TUI key `n`) to rescan, like it already does with Jellyfin.

## Tasks

- [x] T1 (S1, S2) Config `music_dir`, remote spec parsing, separate music archive, `music-folder` command — inline — 9821481
- [x] T2 (S3, S7) yt-dlp music download options: 320k MP3, square cover, tags, `NN. title` naming — inline — 9821481 + tag cleanup in slice 2
- [x] T3 (S2, S4, S5, S6, S7) Service: resolve music link, apply artist/album, route local vs SSH upload; CLI `download --music --artist --album` — inline — 9821481 + no-overwrite upload in slice 2
- [x] T4 (S1, S4, S5) TUI: `m` music folder, "Save as music" in link dialog, artist/album confirm dialog — inline
- [x] T5 (S1-S7) README — inline
- [x] T6 (S8) Navidrome rescan after music downloads: config, CLI, TUI, README — inline

## Log

- L1 (user): "Me gustaría al igual que tenemos el feature Podcast, tener el feature Music que nos permita guardar musica en la carpeta que le digamos. Me gustaria  poder tener la opcion de que fuera a un servidor, por ejemplo, yo tengo mi steamdeck en red y la musica la ugardo en /srv/musica... Chequea el formato que uso en esa carpeta"
- L2 (user): "en mis alias tienes deck y ahi lo dice" → `alias deck="ssh groveh@192.168.1.70"`; inspected `/srv/musica` (format in S3; Deck has scp/ssh but no rsync).
- L3 (user decisions): origen "Links de álbum/playlist"; metadatos "Automático + confirmar"; servidor "scp integrado (Recomendado)".
- L4 (user): "tambien pueden haber cancioens sueltas" → default S7.
- L5 (evidence): real run to the Deck (`/tmp/feedtube-test`, removed after): 320 kbps MP3, cover cropped 360x360, artist/album/album_artist/date tags, staging emptied, music archive written. Found and fixed: video description and YouTube category leaked as tags (now cleared); upload used `mv -f` and could replace an existing song (now refuses, verified on the Deck).
- L6 (evidence): differential check of unrequested CLI commands (folder, podcast-folder, list, jellyfin, download, add --podcast) vs main: identical except the intended `download --help`. Slice 1 was 636 lines (over the ~400 target); slice 2 holds TUI + README + fixes (commit b1ad2d4).
- L7 (review): native review (risk + resilience, base main) found CRITICAL R4 — a cut-off SSH upload installed a truncated song and blocked retries. Fixed in a767385 (remote size check before rename; same-size existing file = already uploaded; hosts starting with '-' refused), verified on the Deck; validator approved, authority burned. Open advisory: R1-002 TOCTOU between `[ -e ]` and `mv -f` (only a concurrent writer on the server could be affected).
- L8 (user): "actualiza navidrome porfa" → chose "Que FeedTube lo reescanee solo". Navidrome runs on the Deck in Docker behind Caddy at http://100.108.58.100/musica, scans /srv/musica hourly.
- L9 (evidence): T6 test-first (7 RED then GREEN, 111 passed). Real probe against the Deck: `http://100.108.58.100/musica` answers the Subsonic API (`Wrong username or password` with bogus creds); without `/musica` → HTTP 404. Real scan with the user's admin credentials not run (credentials are the user's).
- L10 (verify, Risk item 2): S8 unmet → B1 unhandled odd replies (BadStatusLine/IncompleteRead/non-dict JSON) crashed the TUI and its traceback showed the password; B2 `navidrome "" u p` silently ignored. Fixed (best-effort catch-all, typed parsing; empty URL rejected) with the verifier's probes as tests. Also A1 config.json now 0600, A3 README clarifies http exposure. A2 (benign extra scan race) left.
- L11 (user): "ok subelo directamenteal proyecto" → fixed review advisories (CLI asks the Navidrome password hidden when omitted; config temp file created 0600 via os.open), merged to main and pushed without PR.
