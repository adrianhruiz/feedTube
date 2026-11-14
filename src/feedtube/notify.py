import hashlib
import json
import os
import shutil
import subprocess
from urllib.parse import urlencode
import urllib.error
import urllib.request


def desktop_notify(title: str, body: str) -> None:
    """Best-effort desktop notification; silently does nothing without notify-send."""
    if not shutil.which("notify-send"):
        return
    try:
        subprocess.run(["notify-send", "-a", "FeedTube", title, body], check=False, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


def refresh_jellyfin(url: str, api_key: str) -> str | None:
    """Ask Jellyfin to rescan its libraries. Returns an error message, or None on success."""
    request = urllib.request.Request(
        url.rstrip("/") + "/Library/Refresh",
        method="POST",
        headers={"Authorization": f'MediaBrowser Token="{api_key}"'},
    )
    try:
        with urllib.request.urlopen(request, timeout=10):
            return None
    except urllib.error.HTTPError as exc:
        return f"Jellyfin refresh failed: HTTP {exc.code}"
    except (urllib.error.URLError, OSError) as exc:
        return f"Jellyfin refresh failed: {getattr(exc, 'reason', exc)}"


def refresh_navidrome(url: str, user: str, password: str) -> str | None:
    """Ask Navidrome (Subsonic API) to scan for new music. Returns an error message, or None on success.

    Authenticates with a salted token, md5(password + salt), so the password itself never travels.
    """
    salt = os.urandom(8).hex()
    query = urlencode(
        {
            "u": user,
            "t": hashlib.md5((password + salt).encode()).hexdigest(),
            "s": salt,
            "v": "1.16.1",
            "c": "feedtube",
            "f": "json",
        }
    )
    unexpected = "Navidrome scan failed: unexpected reply (is the URL the Navidrome base URL?)"
    # Best effort: no reply, however odd, may raise (a traceback would show the password in its locals).
    try:
        with urllib.request.urlopen(f"{url.rstrip('/')}/rest/startScan?{query}", timeout=10) as response:
            body = json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return f"Navidrome scan failed: HTTP {exc.code}"
    except (urllib.error.URLError, OSError) as exc:
        return f"Navidrome scan failed: {getattr(exc, 'reason', exc)}"
    except Exception:
        return unexpected
    reply = body.get("subsonic-response") if isinstance(body, dict) else None
    if not isinstance(reply, dict):
        return unexpected
    if reply.get("status") != "ok":
        error = reply.get("error")
        message = error.get("message") if isinstance(error, dict) else None
        return f"Navidrome scan failed: {message or 'unknown error'}"
    return None
