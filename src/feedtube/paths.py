import os
from pathlib import Path


def _xdg(var: str, fallback: str) -> Path:
    return Path(os.environ.get(var) or Path.home() / fallback) / "feedtube"


def config_file() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config") / "config.json"


def state_file() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share") / "state.json"


def archive_file() -> Path:
    """yt-dlp download archive: one line per downloaded video."""
    return _xdg("XDG_DATA_HOME", ".local/share") / "archive.txt"


def music_archive_file() -> Path:
    """Archive of songs saved as music, separate so a video and its music copy are independent."""
    return _xdg("XDG_DATA_HOME", ".local/share") / "music-archive.txt"


def staging_dir() -> Path:
    """Where songs for a remote music folder wait until they are uploaded."""
    return _xdg("XDG_CACHE_HOME", ".cache") / "music"
