"""QuickTime audio (.qta), the format newer Apple Voice Memos save in. Most browsers can't play it, and a
spatial recording holds a second track (Apple's APAC codec) that ffmpeg can't decode, next to a normal one.
So an upload is turned into a plain .m4a before it is stored."""

import json
import subprocess
from pathlib import Path


class BadAudio(ValueError):
    pass


def _pick_track(path: Path) -> tuple[int, str]:
    """(stream index, codec) of the track to keep: AAC if there is one, else the first ffmpeg knows."""
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index,codec_name", "-of", "json", str(path)],
        capture_output=True, text=True,
    )
    streams = json.loads(result.stdout or "{}").get("streams", []) if result.returncode == 0 else []
    # ffprobe leaves codec_name out (or says "unknown") for a codec it doesn't know, such as APAC.
    known = [(s["index"], s["codec_name"]) for s in streams if s.get("codec_name", "unknown") != "unknown"]
    if not known:
        raise BadAudio("no readable audio track")
    return next((t for t in known if t[1] == "aac"), known[0])


def to_m4a(path: Path, dest: Path) -> None:
    """Blocking. AAC is copied as is (fast, lossless); anything else (e.g. Apple Lossless) is re-encoded."""
    index, codec = _pick_track(path)
    args = ["-c:a", "copy"] if codec == "aac" else ["-c:a", "aac", "-b:a", "96k"]
    result = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(path), "-map", f"0:{index}", *args, "-movflags", "+faststart", str(dest)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise BadAudio((result.stderr.strip().splitlines() or ["conversion failed"])[-1])
