from dataclasses import dataclass, field

TABS = ("videos", "streams", "shorts")


@dataclass
class Channel:
    name: str
    url: str
    # Feeds whose new uploads are downloaded automatically. Empty = saved for manual picking.
    tabs: list[str] = field(default_factory=lambda: ["videos"])
    # Podcast channels are saved as MP3 audio in the podcast folder.
    podcast: bool = False

    @property
    def subscribed(self) -> bool:
        return bool(self.tabs)


@dataclass(frozen=True)
class Entry:
    id: str
    title: str
    url: str
    tab: str
    live_status: str | None = None
    channel: str = ""  # channel URL, set once the entry is tied to a saved channel
    duration: float | None = None
    availability: str | None = None  # "subscriber_only" = members-only
    folder: str = ""  # destination folder for direct links; empty = the saved channel's folder
    # Set when the entry is saved as music: <music folder>/<artist>/<album>/NN. <title>.mp3
    artist: str = ""
    album: str = ""
    track: int = 0  # position in the album; 0 = loose song, no number
    track_total: int = 0

    @property
    def music(self) -> bool:
        return bool(self.album)

    @property
    def key(self) -> str:
        """Queue key: a video and its music copy are different downloads."""
        return f"music:{self.id}" if self.music else self.id


@dataclass
class Link:
    """What a direct video or playlist URL points to."""

    channel: str | None
    channel_urls: list[str]  # uploader/channel URLs, used to match a saved channel
    playlist: str | None  # playlist title, None for a single video
    entries: list[Entry]
