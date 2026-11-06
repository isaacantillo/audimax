"""Deterministic offline stand-ins for every AI call (AI_STUB=1). Same shapes, no network.

Good enough to exercise the whole pipeline and UI. The text is obviously fake."""

import subprocess
from pathlib import Path
from typing import Any

from pydantic import BaseModel

def ask(system: str, user: str, schema: type[BaseModel]) -> Any:
    """No structured LLM call is made in stub mode (translation is stubbed before it gets here)."""
    raise NotImplementedError(f"no stub for {schema.__name__}")


def complete(messages: list[dict[str, str]]) -> str:
    if "SUMMARY_REQUEST" in messages[0]["content"]:
        return "## Summary\n\n- Stub summary of the lecture.\n- Second point."
    if "TITLE_REQUEST" in messages[0]["content"]:
        return "Stub Lecture Title"
    return "Stub answer."


def transcript(path: Path) -> dict[str, Any]:
    """Fake German transcript for any audio file: ~2.5 words/second, a sentence every 9 words."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    duration = float(out)
    words = []
    for i in range(int(duration * 2.5)):
        end_of_sentence = i % 9 == 8
        tag = "".join(chr(97 + int(d)) for d in str(i))  # letters, so "Wort8." is not mistaken for a date
        word = f"Wort{tag}" if i % 7 else f"Softwareentwicklung{tag}"
        words.append(
            {"word": word + ("." if end_of_sentence else ""), "start": round(i / 2.5, 2), "end": round(i / 2.5 + 0.35, 2)}
        )
    return {"language": "german", "duration": duration, "text": " ".join(w["word"] for w in words), "words": words,
            "segments": [{"start": 0.0, "end": duration, "text": " ".join(w["word"] for w in words)}]}
