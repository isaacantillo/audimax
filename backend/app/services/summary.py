"""The study summary of a lecture, written from its English text (the translation, or the transcript of an
English lecture), and a title written from the summary."""

from app.services import llm

MAX_CHARS = 150_000

SUMMARY_SYSTEM = """SUMMARY_REQUEST. You write a study summary of {source}. Markdown, in English, structured as: a two-sentence overview;
"Key concepts" (each with the German term in brackets where the lecture uses one);
"Examples and tips"; "Exam hints" (only what the lecturer actually flagged as exam-relevant,
omit the section if none). Be concrete, do not invent anything, do not exceed 600 words."""


SOURCES = {
    "de": "a German university lecture from its English translation",
    "en": "an English-language university lecture from its transcript",
}

TITLE_SYSTEM = """TITLE_REQUEST. Write the title of a university lecture from its study summary:
what it is about, specific, at most 8 words, in English. Reply with the title only: no quotes, no
"Lecture:" prefix, no trailing period."""


async def summarize(title: str, english: str, language: str = "de") -> str:
    return await llm.complete(
        [
            {"role": "system", "content": SUMMARY_SYSTEM.format(source=SOURCES.get(language, SOURCES["de"]))},
            {"role": "user", "content": f"Lecture: {title}\n\n{english[:MAX_CHARS]}"},
        ]
    )


async def title(summary: str) -> str:
    """A short title from the summary; "" if the model gives nothing usable."""
    raw = await llm.complete([{"role": "system", "content": TITLE_SYSTEM}, {"role": "user", "content": summary[:8000]}])
    line = (raw.strip().splitlines() or [""])[0]
    return line.strip().strip("\"'*#").removeprefix("Lecture:").strip().rstrip(".")[:200]
