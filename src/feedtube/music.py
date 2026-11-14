"""Music library helpers: naming like a tagged music collection, and uploads to a remote SSH folder."""

import re
import shlex
import subprocess
from pathlib import Path

from yt_dlp.utils import sanitize_filename

SINGLES = "Singles"
UNKNOWN_ARTIST = "Unknown Artist"
# user@host:/path or host:~/path — never a local path (absolute, ~, ./ or containing a slash before the colon).
# A leading '-' is refused so the host can never be read as an ssh option.
_REMOTE = re.compile(r"^(?P<host>[^/:~.\-][^/:]*):(?P<path>.+)$")


def parse_remote(spec: str) -> tuple[str, str] | None:
    """(host, path) for an SSH destination like `user@host:/srv/musica`, None for a local folder."""
    match = _REMOTE.match(spec.strip())
    return (match["host"], match["path"]) if match else None


def music_folder_name(name: str) -> str:
    """Folder name for an artist or album: `A: B` becomes `A - B` and `AC/DC` becomes `AC_DC`, in plain ASCII
    rather than yt-dlp's look-alike Unicode characters."""
    name = re.sub(r"\s*:\s*", " - ", name.strip())
    return sanitize_filename(re.sub(r"[/\\]", "_", name)).strip() or "_"


def default_artist(channel: str | None) -> str:
    """YouTube Music's auto-generated channels are named `<artist> - Topic`."""
    name = re.sub(r"\s+-\s+Topic$", "", (channel or "").strip())
    return name or UNKNOWN_ARTIST


def default_album(playlist: str | None) -> str:
    """YouTube Music album playlists are titled `Album - <title>`; a single video goes to Singles."""
    if not playlist:
        return SINGLES
    return re.sub(r"^Album\s+-\s+", "", playlist.strip()) or SINGLES


def ssh_upload(local: Path, host: str, remote_path: str) -> None:
    """Copy a file to host:remote_path over SSH (only ssh is needed remotely), via a .part file renamed at the end.

    The size is checked on the server before the rename, so a cut-off transfer never installs a truncated song.
    An existing file of the same size counts as already uploaded; any other existing file is never replaced.
    """
    if remote_path.startswith("~/"):
        remote_path = remote_path[2:]  # relative to the remote home, where ssh starts
    remote_dir = remote_path.rsplit("/", 1)[0] if "/" in remote_path else "."
    part = f"{remote_path}.part"
    q = shlex.quote
    target, size = q(remote_path), local.stat().st_size
    command = (
        f"mkdir -p {q(remote_dir)} && "
        f"if [ -e {target} ]; then [ \"$(wc -c < {target})\" -eq {size} ] && exit 0; "
        f"echo {q('already exists on the server: ' + remote_path)} >&2; exit 17; fi && "
        f"cat > {q(part)} && if [ \"$(wc -c < {q(part)})\" -ne {size} ]; then rm -f {q(part)}; "
        f"echo {q('incomplete upload: ' + remote_path)} >&2; exit 18; fi && "
        f"mv -f {q(part)} {target}"
    )
    with local.open("rb") as data:
        try:
            subprocess.run(
                ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, command],
                stdin=data,
                capture_output=True,
                check=True,
                timeout=600,
            )
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or b"").decode(errors="replace").strip() or f"exit code {exc.returncode}"
            raise RuntimeError(f"upload to {host} failed: {detail}") from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"upload to {host} timed out") from exc
