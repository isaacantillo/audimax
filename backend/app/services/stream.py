"""Import a lecture from a link: an HLS playlist (.m3u8, e.g. u:stream / Opencast) or a direct
video/audio URL. ffmpeg fetches the stream and keeps only the audio track."""

import ipaddress
import socket
import subprocess
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

# Everything ffmpeg needs for http(s) HLS, and nothing that reads local files or other schemes.
_PROTOCOLS = "http,https,tcp,tls,crypto,hls"
# 76 min of u:stream downloads in ~2.5 min; allow slow servers, but never hang a worker forever.
TIMEOUT_SECONDS = 2 * 60 * 60


MAX_REDIRECTS = 5
WEB_PAGE = (
    "This link opens a web page{login}, not a video stream. Paste the stream's own link instead "
    "(it ends in .m3u8): click the ⓘ next to “Import from a link” to see how to find it."
)
NEEDS_LOGIN = "The link needs a login (the server answered {code}). Paste the stream's own .m3u8 link: click the ⓘ to see how to find it."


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


def _client() -> httpx.Client:
    return httpx.Client(timeout=15, follow_redirects=False, headers={"User-Agent": "Audimax/1.0 (lecture import)"})


def probe(url: str) -> None:
    """Fetch the first bytes of the link (following redirects, each checked like the link itself) and reject
    what can never be imported: a web page such as Moodle's lecture page, a login, a dead link. Anything
    else (a playlist, a media file) is left for ffmpeg."""
    redirected_to_login = False
    with _client() as client:
        for _ in range(MAX_REDIRECTS + 1):
            check_url(url)
            try:
                with client.stream("GET", url) as r:
                    if r.is_redirect and "location" in r.headers:
                        next_url = urljoin(url, r.headers["location"])
                        redirected_to_login |= urlparse(next_url).hostname != urlparse(url).hostname and any(
                            w in next_url.lower() for w in ("login", "sso", "auth", "idp")
                        )
                        url = next_url
                        continue
                    if r.status_code in (401, 403):
                        raise BadLink(NEEDS_LOGIN.format(code=r.status_code))
                    if r.status_code in (404, 410):
                        raise BadLink("Nothing was found at that link (the server answered 404). Check that it is complete.")
                    if r.status_code >= 400:
                        raise BadLink(f"The server refused the link (it answered {r.status_code}).")
                    head = b""
                    for chunk in r.iter_bytes():
                        head += chunk
                        if len(head) >= 512:
                            break
            except httpx.HTTPError as exc:
                raise BadLink(f"Couldn't reach the link: {type(exc).__name__}.") from None
            start = head.lstrip()[:15].lower()
            if start.startswith(b"#extm3u"):
                return
            if "html" in r.headers.get("content-type", "").lower() or start.startswith((b"<!doctype", b"<html")):
                raise BadLink(WEB_PAGE.format(login=" (it asks for a login)" if redirected_to_login else ""))
            return
    raise BadLink("The link redirects too many times.")


def check_link(url: str) -> str:
    """Everything checked before a lecture is created: the address, then what is actually there."""
    url = check_url(url)
    probe(url)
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
        if "4XX" in detail or "401" in detail or "403" in detail:
            detail = f"the server refused it (the link may need a login or have expired) [{detail}]"
        raise RuntimeError(f"could not download the stream: {detail}")
    if not dest.exists() or dest.stat().st_size < 1024:
        raise RuntimeError("the stream has no audio")
