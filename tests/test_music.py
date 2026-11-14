import subprocess

import pytest

from feedtube.cli import main
from feedtube.models import Entry, Link
from feedtube.music import default_album, default_artist, music_folder_name, parse_remote, ssh_upload
from feedtube.service import FeedTube
from feedtube.youtube import download_options

from .test_service import FakeGateway, entry

PLAYLIST = "https://www.youtube.com/playlist?list=OLAK"
SONG = "https://www.youtube.com/watch?v=t1"
REMOTE = "groveh@192.168.1.70:/srv/musica"


def album_link(n=3):
    return Link(
        "Koji Kondo - Topic",
        ["https://www.youtube.com/channel/UCkoji"],
        "Album - The Legend of Zelda: Ocarina of Time",
        [entry(f"t{i}") for i in range(1, n + 1)],
    )


class Uploader:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def __call__(self, local, host, remote_path):
        assert local.exists()
        if self.fail:
            raise RuntimeError("ssh: connect to host 192.168.1.70: No route to host")
        self.calls.append((local.name, host, remote_path))


@pytest.fixture
def make(tmp_path):
    def factory(music_dir, uploader=None):
        gateway = FakeGateway({})
        gateway.links = {PLAYLIST: album_link(), SONG: Link("Koji Kondo - Topic", [], None, [entry("t1")])}
        service = FeedTube(
            gateway, tmp_path / "c.json", tmp_path / "s.json", tmp_path / "a.txt",
            music_archive_path=tmp_path / "ma.txt", staging_dir=tmp_path / "staging", uploader=uploader,
        )
        if music_dir:
            service.set_music_dir(music_dir)
        return service

    return factory


# S2 / S3 helpers -------------------------------------------------------------


@pytest.mark.parametrize(
    "spec, expected",
    [
        (REMOTE, ("groveh@192.168.1.70", "/srv/musica")),
        ("deck:~/Music", ("deck", "~/Music")),
        ("/srv/musica", None),
        ("~/Music", None),
        ("./a:b", None),
        ("-oProxyCommand=x:/p", None),
    ],
)
def test_parse_remote(spec, expected):
    assert parse_remote(spec) == expected


def test_album_folder_writes_colon_as_dash_like_the_deck():
    assert music_folder_name("The Legend of Zelda: Ocarina of Time") == "The Legend of Zelda - Ocarina of Time"
    assert music_folder_name("AC/DC") == "AC_DC"


def test_defaults_strip_youtube_music_decorations():
    assert default_artist("Koji Kondo - Topic") == "Koji Kondo"
    assert default_artist(None) == "Unknown Artist"
    assert default_album("Album - Ocarina of Time") == "Ocarina of Time"
    assert default_album("My mix") == "My mix"


# S1 music folder -------------------------------------------------------------


def test_music_folder_keeps_remote_spec_and_expands_local(make, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    service = make(REMOTE)
    assert service.config.music_dir == REMOTE
    service.set_music_dir("~/Music")
    assert service.config.music_dir == str(tmp_path / "Music")


def test_music_requires_music_folder(make):
    with pytest.raises(ValueError, match="music folder"):
        make(None).resolve_music(PLAYLIST)


# S3 / S5 / S7 resolving ------------------------------------------------------


def test_playlist_resolves_to_numbered_album_with_defaults(make):
    artist, album, entries = make(REMOTE).resolve_music(PLAYLIST)
    assert (artist, album) == ("Koji Kondo", "The Legend of Zelda: Ocarina of Time")
    assert [(e.id, e.track, e.track_total) for e in entries] == [("t1", 1, 3), ("t2", 2, 3), ("t3", 3, 3)]


def test_single_video_defaults_to_singles_without_track_number(make):
    artist, album, entries = make(REMOTE).resolve_music(SONG)
    assert (artist, album) == ("Koji Kondo", "Singles")
    assert [(e.track, e.track_total) for e in entries] == [(0, 0)]


def test_apply_music_uses_edited_artist_and_album(make):
    service = make(REMOTE)
    _, _, entries = service.resolve_music(PLAYLIST)
    tagged = service.apply_music(entries, " Nintendo ", " The Legend of Zelda: Ocarina of Time ")
    assert {(e.artist, e.album) for e in tagged} == {("Nintendo", "The Legend of Zelda: Ocarina of Time")}
    assert service.source_label(tagged[0]) == "Nintendo / The Legend of Zelda: Ocarina of Time"


def test_apply_music_rejects_empty_artist_or_album(make):
    service = make(REMOTE)
    _, _, entries = service.resolve_music(PLAYLIST)
    with pytest.raises(ValueError, match="artist and album"):
        service.apply_music(entries, "", "x")


# S1 / S3 local download ------------------------------------------------------


def test_local_music_goes_to_artist_album_and_music_archive(make, tmp_path):
    service = make(str(tmp_path / "Music"))
    service.archive_path.write_text("youtube t1\n")  # already saved as a video: music is independent
    _, _, entries = service.resolve_music(PLAYLIST)
    tagged = service.apply_music(entries, "Nintendo", "The Legend of Zelda: Ocarina of Time")
    assert service.download(tagged[0]) is True
    assert service.gateway.downloads == [("t1", tmp_path / "Music" / "Nintendo" / "The Legend of Zelda - Ocarina of Time")]
    assert service.gateway.music == [True]
    assert service.music_downloaded() == {"t1"}
    assert service.downloaded() == {"t1"}  # video archive untouched
    assert service.is_downloaded(tagged[1]) is False


def test_music_already_in_music_archive_is_not_downloaded_again(make, tmp_path):
    service = make(str(tmp_path / "Music"))
    _, _, entries = service.resolve_music(PLAYLIST)
    tagged = service.apply_music(entries, "Nintendo", "Zelda")
    service.music_archive_path.write_text("youtube t1\n")
    assert service.download(tagged[0]) is True
    assert service.gateway.downloads == []


# S2 / S6 remote upload -------------------------------------------------------


def test_remote_music_is_uploaded_then_archived_and_staging_cleaned(make, tmp_path):
    uploader = Uploader()
    service = make(REMOTE, uploader)
    _, _, entries = service.resolve_music(PLAYLIST)
    tagged = service.apply_music(entries, "Nintendo", "The Legend of Zelda: Ocarina of Time")
    assert service.download(tagged[1]) is True
    assert uploader.calls == [
        ("t2.mp3", "groveh@192.168.1.70", "/srv/musica/Nintendo/The Legend of Zelda - Ocarina of Time/t2.mp3")
    ]
    assert service.music_downloaded() == {"t2"}
    assert not any((tmp_path / "staging").iterdir())


def test_failed_upload_is_not_archived_and_reports_error(make, tmp_path):
    service = make(REMOTE, Uploader(fail=True))
    _, _, entries = service.resolve_music(PLAYLIST)
    tagged = service.apply_music(entries, "Nintendo", "Zelda")
    logs = []
    assert service.download(tagged[0], on_log=logs.append) is False
    assert service.music_downloaded() == set()
    assert logs and "No route to host" in logs[0]
    assert not any((tmp_path / "staging").iterdir())


def run_remote_locally(monkeypatch, keep_bytes=None):
    """Run the generated remote command with bash, optionally cutting the stream like a dropped connection."""
    calls = []
    real_run = subprocess.run

    def fake_run(cmd, stdin, capture_output, check, timeout):
        calls.append(cmd)
        data = stdin.read()
        if keep_bytes is not None:
            data = data[:keep_bytes]
        return real_run(["bash", "-c", cmd[-1]], input=data, capture_output=True, check=True)

    monkeypatch.setattr("feedtube.music.subprocess.run", fake_run)
    return calls


@pytest.fixture
def song(tmp_path):
    path = tmp_path / "local.mp3"
    path.write_bytes(b"ID3" + b"x" * 1000)
    return path


def remote_song(tmp_path):
    return tmp_path / "srv" / "Zelda's" / "05. Inside a House.mp3"


def test_ssh_upload_installs_quoted_path_without_leftovers(tmp_path, monkeypatch, song):
    calls = run_remote_locally(monkeypatch)
    target = remote_song(tmp_path)
    ssh_upload(song, "deck", str(target))
    assert calls[0][:3] == ["ssh", "-o", "BatchMode=yes"] and calls[0][-2] == "deck"
    assert target.read_bytes() == song.read_bytes()
    assert sorted(p.name for p in target.parent.iterdir()) == [target.name]


def test_ssh_upload_cut_off_never_installs_truncated_song(tmp_path, monkeypatch, song):
    run_remote_locally(monkeypatch, keep_bytes=100)
    target = remote_song(tmp_path)
    with pytest.raises(RuntimeError, match="incomplete upload"):
        ssh_upload(song, "deck", str(target))
    assert list(target.parent.iterdir()) == []


def test_ssh_upload_same_size_existing_song_counts_as_uploaded(tmp_path, monkeypatch, song):
    run_remote_locally(monkeypatch)
    target = remote_song(tmp_path)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"y" * song.stat().st_size)
    ssh_upload(song, "deck", str(target))
    assert target.read_bytes() == b"y" * song.stat().st_size


def test_ssh_upload_never_overwrites_a_different_song(tmp_path, monkeypatch, song):
    run_remote_locally(monkeypatch)
    target = remote_song(tmp_path)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"older song")
    with pytest.raises(RuntimeError, match="already exists on the server"):
        ssh_upload(song, "deck", str(target))
    assert target.read_bytes() == b"older song"


def test_ssh_upload_home_relative_root(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(
        "feedtube.music.subprocess.run",
        lambda cmd, **kw: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, b"", b""),
    )
    song = tmp_path / "a.mp3"
    song.write_bytes(b"")
    ssh_upload(song, "deck", "~/Music/A/a.mp3")
    assert calls[0][-1].startswith("mkdir -p Music/A && ")


def test_ssh_upload_failure_raises_with_stderr(tmp_path, monkeypatch):
    def fake_run(cmd, **kw):
        raise subprocess.CalledProcessError(255, cmd, b"", b"ssh: Could not resolve hostname deck\n")

    monkeypatch.setattr("feedtube.music.subprocess.run", fake_run)
    song = tmp_path / "a.mp3"
    song.write_bytes(b"")
    with pytest.raises(RuntimeError, match="Could not resolve hostname deck"):
        ssh_upload(song, "deck", "/srv/musica/a.mp3")


# S3 / S7 yt-dlp options ------------------------------------------------------


def music_entry(track, total):
    return Entry("t1", "Inside a House", "u", "videos", artist="Nintendo", album="Zelda: OoT", track=track, track_total=total)


def test_music_options_320k_mp3_square_png_cover_and_numbered_name(tmp_path):
    opts = download_options(tmp_path, tmp_path / "a.txt", audio_only=True, music=music_entry(5, 87))
    assert opts["outtmpl"] == str(tmp_path / "05. %(track,title).150B.%(ext)s")
    keys = [pp["key"] for pp in opts["postprocessors"]]
    assert keys == ["FFmpegThumbnailsConvertor", "FFmpegExtractAudio", "FFmpegMetadata", "EmbedThumbnail"]
    assert opts["postprocessors"][0]["format"] == "png"
    assert opts["postprocessors"][1]["preferredquality"] == "320"
    assert opts["postprocessor_args"] == {"thumbnailsconvertor+ffmpeg_o": ["-vf", "crop=min(iw\\,ih):min(iw\\,ih)"]}


def test_music_track_number_widens_for_100_track_albums(tmp_path):
    opts = download_options(tmp_path, tmp_path / "a.txt", audio_only=True, music=music_entry(7, 120))
    assert opts["outtmpl"].endswith("007. %(track,title).150B.%(ext)s")


def test_single_has_no_track_number(tmp_path):
    opts = download_options(tmp_path, tmp_path / "a.txt", audio_only=True, music=music_entry(0, 0))
    assert opts["outtmpl"] == str(tmp_path / "%(track,title).150B.%(ext)s")


def test_music_tags_override_youtube_metadata():
    from feedtube.youtube import MusicTagsPP

    pp = MusicTagsPP(None, music_entry(5, 87))
    _, info = pp.run({"title": "Inside a House", "uploader": "Koji Kondo - Topic"})
    assert info["meta_album"] == "Zelda: OoT"
    assert info["meta_album_artist"] == "Nintendo"
    assert info["meta_artist"] == "Nintendo"
    assert info["meta_track"] == "5/87"
    # The video description and YouTube category are not song metadata.
    assert (info["meta_description"], info["meta_synopsis"], info["meta_genre"]) == ("", "", "")
    _, info = pp.run({"artist": "Koji Kondo"})
    assert info["meta_artist"] == "Koji Kondo"  # YouTube Music's track artist wins over the album artist
    _, info = MusicTagsPP(None, music_entry(0, 0)).run({})
    assert "meta_track" not in info


def test_podcast_options_unchanged_by_music_support(tmp_path):
    opts = download_options(tmp_path, tmp_path / "a.txt", audio_only=True)
    assert opts["postprocessors"][0] == {"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"}
    assert opts["postprocessors"][1]["preferredquality"] == "0"
    assert "postprocessor_args" not in opts


# S1 / S4 / S5 CLI ------------------------------------------------------------


@pytest.fixture
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


def test_music_folder_command_sets_and_shows(isolated_home, capsys):
    assert main(["music-folder"]) == 0
    assert capsys.readouterr().out.strip() == "(not set)"
    assert main(["music-folder", REMOTE]) == 0
    assert capsys.readouterr().out.strip() == REMOTE
    assert main(["music-folder"]) == 0
    assert capsys.readouterr().out.strip() == REMOTE


def test_download_music_without_music_folder_fails(isolated_home, capsys):
    assert main(["download", SONG, "--music"]) == 1
    assert "music folder" in capsys.readouterr().err


def test_artist_and_album_require_music(isolated_home, capsys):
    with pytest.raises(SystemExit):
        main(["download", SONG, "--album", "X"])
    assert "--artist/--album require --music" in capsys.readouterr().err


def test_download_music_command_uses_overrides(isolated_home, tmp_path, monkeypatch, capsys):
    gateway = FakeGateway({})
    gateway.links = {PLAYLIST: album_link(2)}
    monkeypatch.setattr("feedtube.service.YtDlpGateway", lambda: gateway)
    assert main(["music-folder", str(tmp_path / "Music")]) == 0
    capsys.readouterr()
    assert main(["download", PLAYLIST, "--music", "--artist", "Nintendo"]) == 0
    out = capsys.readouterr().out
    album = tmp_path / "Music" / "Nintendo" / "The Legend of Zelda - Ocarina of Time"
    assert f"Music: Nintendo / The Legend of Zelda: Ocarina of Time -> {album}" in out
    assert out.strip().endswith("2 song(s) downloaded")
    assert [d for d in gateway.downloads] == [("t1", album), ("t2", album)]


# S8 Navidrome -----------------------------------------------------------------


def test_navidrome_command_sets_and_shows_without_password(isolated_home, capsys):
    assert main(["navidrome"]) == 0
    assert capsys.readouterr().out.strip() == "(not set)"
    assert main(["navidrome", "http://100.108.58.100/musica", "groveh", "s3cret"]) == 0
    out = capsys.readouterr().out.strip()
    assert out == "http://100.108.58.100/musica (user groveh, password set)"
    assert main(["navidrome"]) == 0
    assert "s3cret" not in capsys.readouterr().out


def test_navidrome_command_requires_user(isolated_home, capsys):
    with pytest.raises(SystemExit):
        main(["navidrome", "http://h/musica"])
    assert "user and password are required" in capsys.readouterr().err


def test_navidrome_command_asks_password_hidden_when_omitted(isolated_home, monkeypatch, capsys):
    prompts = []
    monkeypatch.setattr("getpass.getpass", lambda prompt: prompts.append(prompt) or "typed-pw")
    assert main(["navidrome", "http://h/musica", "groveh"]) == 0
    assert prompts == ["Navidrome password for groveh: "]
    assert capsys.readouterr().out.strip() == "http://h/musica (user groveh, password set)"
    from feedtube.store import Config
    from feedtube import paths
    assert Config.load(paths.config_file()).navidrome_password == "typed-pw"


def test_navidrome_command_empty_typed_password_is_rejected(isolated_home, monkeypatch, capsys):
    monkeypatch.setattr("getpass.getpass", lambda prompt: "")
    with pytest.raises(SystemExit):
        main(["navidrome", "http://h/musica", "groveh"])
    assert "user and password are required" in capsys.readouterr().err


def test_music_download_asks_navidrome_to_rescan(isolated_home, tmp_path, monkeypatch, capsys):
    gateway = FakeGateway({})
    gateway.links = {SONG: Link("Koji Kondo - Topic", [], None, [entry("t1")])}
    monkeypatch.setattr("feedtube.service.YtDlpGateway", lambda: gateway)
    scans = []
    monkeypatch.setattr("feedtube.notify.refresh_navidrome", lambda *a: scans.append(a))
    main(["music-folder", str(tmp_path / "Music")])
    main(["navidrome", "http://h/musica", "groveh", "pw"])
    assert main(["download", SONG, "--music"]) == 0
    assert scans == [("http://h/musica", "groveh", "pw")]
    assert "Navidrome library scan requested." in capsys.readouterr().out
    assert main(["download", SONG, "--music"]) == 0  # nothing new: no scan
    assert len(scans) == 1


def test_video_download_does_not_touch_navidrome(isolated_home, tmp_path, monkeypatch):
    gateway = FakeGateway({})
    gateway.links = {SONG: Link("Foo", [], None, [entry("t1")])}
    monkeypatch.setattr("feedtube.service.YtDlpGateway", lambda: gateway)
    scans = []
    monkeypatch.setattr("feedtube.notify.refresh_navidrome", lambda *a: scans.append(a))
    main(["folder", str(tmp_path / "v")])
    main(["navidrome", "http://h/musica", "groveh", "pw"])
    assert main(["download", SONG]) == 0
    assert scans == []


def test_navidrome_command_empty_url_is_rejected(isolated_home, capsys):
    with pytest.raises(SystemExit):
        main(["navidrome", "", "eve", "pw"])
    assert "user and password are required" in capsys.readouterr().err
