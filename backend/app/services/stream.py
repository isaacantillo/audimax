"""Import a lecture from a link: an HLS playlist (.m3u8, e.g. u:stream / Opencast) or a direct
video/audio URL. ffmpeg fetches the stream and keeps only the audio track."""

import ipaddress
import socket
import subprocess
from pathlib import Path
from urllib.parse import urlparse

# Everything ffmpeg needs for http(s) HLS, and nothing that reads local files or other schemes.
_PROTOCOLS = "http,https,tcp,tls,crypto,hls"
# 76 min of u:stream downloads in ~2.5 min; allow slow servers, but never hang a worker forever.
TIMEOUT_SECONDS = 2 * 60 * 60


class BadLink(ValueError):
    pass


def check_url(url: str) -> str:
    """Only http(s) links to public hosts, so the server can't be pointed at its own network."""
    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise BadLink("Paste a full http(s) link, e.g. https://…/playlist.m3u8")
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror:
        raise BadLink(f"Can't find the server {parsed.hostname}") from None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise BadLink("That link points to a private network address")
    return url


def _ffmpeg(url: str, dest: Path, codec: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-protocol_whitelist", _PROTOCOLS,
         "-rw_timeout", "30000000",  # give up on a read that stalls for 30 s
         "-i", url, "-map", "0:a:0", "-vn", *codec, str(dest)],
        capture_output=True, text=True, timeout=TIMEOUT_SECONDS,
    )


def download_audio(url: str, dest: Path) -> None:
    """Blocking. Writes the stream's first audio track to `dest` (.m4a)."""
    check_url(url)
    # HLS audio is almost always AAC: copy it as is (fast, lossless). Re-encode only if that fails.
    result = _ffmpeg(url, dest, ["-c:a", "copy"])
    if result.returncode != 0:
        result = _ffmpeg(url, dest, ["-c:a", "aac", "-b:a", "96k"])
    if result.returncode != 0:
        detail = (result.stderr.strip().splitlines() or ["no details"])[-1]
        raise RuntimeError(f"could not download the stream: {detail}")
    if not dest.exists() or dest.stat().st_size < 1024:
        raise RuntimeError("the stream has no audio")
