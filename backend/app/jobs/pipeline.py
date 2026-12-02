"""The stages of lecture processing as plain async functions. app/jobs/tasks.py wraps each in a
queue task that defers the next stage; tests call them directly.

Every stage is idempotent: it looks at what already exists in the DB and only does what's missing,
so a retry redoes only what is missing. A DB session is never held open across
an AI call."""

import asyncio
import functools
import logging
import tempfile
import uuid
from pathlib import Path

from sqlalchemy import delete, select, update

from app import storage
from app.db import SessionLocal
from app.models import Lecture, LecturePart
from app.models import Unit as UnitRow
from app.services import language
from app.services import stream
from app.services import summary as summary_service
from app.services.transcription import atranscribe, atranslate, build_units

log = logging.getLogger("audimax.pipeline")


def stage(fn):
    """On failure mark the lecture failed with the reason (the Activity page shows it), then re-raise
    so the queue can retry."""

    @functools.wraps(fn)
    async def wrapper(lecture_id: uuid.UUID, *args, **kwargs):
        try:
            return await fn(lecture_id, *args, **kwargs)
        except Exception as exc:
            log.exception("%s failed for lecture %s", fn.__name__, lecture_id)
            async with SessionLocal() as db:
                await db.execute(
                    update(Lecture).where(Lecture.id == lecture_id).values(status="failed", error=f"{fn.__name__}: {exc}"[:1000])
                )
                await db.commit()
            raise

    return wrapper


async def set_status(lecture_id: uuid.UUID, status: str) -> None:
    async with SessionLocal() as db:
        await db.execute(update(Lecture).where(Lecture.id == lecture_id).values(status=status, error=None))
        await db.commit()



async def _units(lecture_id: uuid.UUID) -> list[UnitRow]:
    async with SessionLocal() as db:
        return list((await db.execute(select(UnitRow).where(UnitRow.lecture_id == lecture_id).order_by(UnitRow.n))).scalars())



# ---------- original lecture: [import ->] transcribe -> translate -> summarize ----------

@stage
async def run_import(lecture_id: uuid.UUID, url: str) -> None:
    """Fetch the audio of a linked stream into the lecture's single part (skipped if already there)."""
    await set_status(lecture_id, "downloading")
    async with SessionLocal() as db:
        part = (await db.execute(select(LecturePart).where(LecturePart.lecture_id == lecture_id, LecturePart.n == 0))).scalar_one()
    if not await asyncio.to_thread(storage.exists, part.audio_key):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / part.filename
            await asyncio.to_thread(stream.download_audio, url, path)
            await asyncio.to_thread(storage.put_file, part.audio_key, path)
    await set_status(lecture_id, "uploaded")


@stage
async def run_transcribe(lecture_id: uuid.UUID) -> None:
    await set_status(lecture_id, "transcribing")
    async with SessionLocal() as db:
        parts = list((await db.execute(select(LecturePart).where(LecturePart.lecture_id == lecture_id).order_by(LecturePart.n))).scalars())

    async def one(part: LecturePart) -> None:
        # A stored provider error (from before errors were raised) counts as not transcribed.
        if part.transcript is not None and not part.transcript.get("error"):
            return
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / part.filename
            await asyncio.to_thread(storage.get_to_path, part.audio_key, path)
            data = await atranscribe(path)
        duration = float(data.get("duration") or (data["words"][-1]["end"] if data.get("words") else 0))
        async with SessionLocal() as db:
            await db.execute(update(LecturePart).where(LecturePart.id == part.id).values(transcript=data, duration=duration))
            await db.commit()

    # Two at a time: each upload can be large and the provider call is slow.
    sem = asyncio.Semaphore(2)

    async def limited(part):
        async with sem:
            await one(part)

    await asyncio.gather(*(limited(p) for p in parts))

    async with SessionLocal() as db:
        parts = list((await db.execute(select(LecturePart).where(LecturePart.lecture_id == lecture_id).order_by(LecturePart.n))).scalars())
        offset = 0.0
        for part in parts:
            part.offset = offset
            offset += part.duration
        await db.execute(update(Lecture).where(Lecture.id == lecture_id).values(duration=offset, status="transcribed", error=None))
        await db.commit()


@stage
async def run_translate(lecture_id: uuid.UUID) -> None:
    await set_status(lecture_id, "translating")
    async with SessionLocal() as db:
        parts = list((await db.execute(select(LecturePart).where(LecturePart.lecture_id == lecture_id).order_by(LecturePart.n))).scalars())
        raw = [{"offset": p.offset, "transcript": p.transcript} for p in parts]
    units = build_units(raw)
    if not units:
        raise RuntimeError("the transcript is empty: nothing was recognised in the recording")
    lang = language.detect(" ".join(u.text for u in units), (raw[0]["transcript"] or {}).get("language"))
    # An English lecture needs no translation: only its transcript is kept.
    translations = [None] * len(units) if lang == "en" else await atranslate([u.text for u in units])
    async with SessionLocal() as db:
        await db.execute(update(Lecture).where(Lecture.id == lecture_id).values(language=lang))
        await db.execute(delete(UnitRow).where(UnitRow.lecture_id == lecture_id))
        db.add_all(
            UnitRow(lecture_id=lecture_id, n=u.n, start=u.start, end=u.end, text_de=u.text, text_en=t)
            for u, t in zip(units, translations, strict=True)
        )
        await db.commit()


@stage
async def run_summary(lecture_id: uuid.UUID) -> None:
    """Study summary from the English text (translation, or the transcript of an English lecture), and a
    title written from it if the user gave none. After this the lecture is `ready`."""
    await set_status(lecture_id, "summarizing")
    rows = await _units(lecture_id)
    async with SessionLocal() as db:
        lecture = await db.get(Lecture, lecture_id)
        assert lecture is not None
        title, title_auto, lang = lecture.title, lecture.title_auto, lecture.language or "de"
    summary = await summary_service.summarize(title, " ".join(r.text_en or r.text_de for r in rows), lang)
    values = {"summary": summary, "status": "ready", "error": None}
    if title_auto:
        values |= {"title": await summary_service.title(summary) or title, "title_auto": False}
    async with SessionLocal() as db:
        await db.execute(update(Lecture).where(Lecture.id == lecture_id).values(**values))
        await db.commit()
