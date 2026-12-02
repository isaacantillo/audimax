import asyncio
import datetime
import re
import tempfile
import uuid
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import storage
from app.auth import current_user
from app.db import get_session
from app.jobs import tasks
from app.models import Lecture, LecturePart, Unit, User
from app.routers.common import media_url, owned_course, owned_lecture
from app.schemas import lectures as s
from app.schemas.enums import LectureStatus
from app.schemas.lectures import Lecture as LectureRef
from app.schemas.lectures import LectureSummary
from app.services import quicktime, stream
from app.services.export import Line, TranscriptVersion, transcript_text

router = APIRouter(tags=["lectures"])

AUDIO_SUFFIXES = {".m4a", ".mp3", ".wav", ".flac", ".ogg", ".aac", ".mp4", ".webm", ".opus", ".qta"}


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "file"


@router.post("/lectures", response_model=LectureRef, status_code=201)
async def create_lecture(
    course_id: uuid.UUID = Form(),
    title: str = Form(""),
    files: list[UploadFile] = File(...),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """Upload one lecture as one or more recordings, joined in the order they are sent."""
    await owned_course(db, course_id, user)
    bad = [f.filename for f in files if Path(f.filename or "").suffix.lower() not in AUDIO_SUFFIXES]
    if not files or bad:
        raise HTTPException(422, f"Not audio files: {bad or 'no files given'}")

    ordered = files  # the user arranged them: keep that order
    lecture = Lecture(
        course_id=course_id,
        title=title.strip() or re.sub(r"_\d+$", "", Path(ordered[0].filename or "Lecture").stem),
        title_auto=not title.strip(),
    )
    db.add(lecture)
    await db.flush()
    for n, upload in enumerate(ordered):
        filename = _safe(upload.filename or f"part{n}")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f"upload{Path(filename).suffix}"
            with path.open("wb") as out:
                while chunk := await upload.read(1024 * 1024):
                    out.write(chunk)
            if path.suffix.lower() == ".qta":
                converted = Path(tmp) / "converted.m4a"
                try:
                    await asyncio.to_thread(quicktime.to_m4a, path, converted)
                except quicktime.BadAudio as exc:
                    storage.delete_prefix(f"lectures/{lecture.id}/")  # files stored before this one
                    raise HTTPException(422, f"Can't read {upload.filename}: {exc}") from exc
                path, filename = converted, f"{Path(filename).stem}.m4a"
            key = f"lectures/{lecture.id}/parts/{n}-{filename}"
            storage.put_file(key, path)
        db.add(LecturePart(lecture_id=lecture.id, n=n, filename=filename, audio_key=key))
    await db.commit()
    await tasks.defer(tasks.transcribe_lecture, str(lecture.id))
    return LectureRef(id=lecture.id, title=lecture.title)


@router.post("/lectures/import", response_model=LectureRef, status_code=201)
async def import_lecture(
    course_id: uuid.UUID = Form(),
    url: str = Form(description="An HLS playlist (.m3u8) or a direct video/audio link"),
    title: str = Form(""),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """Make a lecture from a link instead of a file. The server downloads the stream (audio only) in the background."""
    await owned_course(db, course_id, user)
    try:
        url = await asyncio.to_thread(stream.check_link, url)
    except stream.BadLink as exc:
        raise HTTPException(422, str(exc)) from exc
    lecture = Lecture(course_id=course_id, title=title.strip() or f"Lecture {datetime.date.today():%d.%m.%Y}", title_auto=not title.strip(), status="downloading")
    db.add(lecture)
    await db.flush()
    filename = "recording.m4a"
    db.add(LecturePart(lecture_id=lecture.id, n=0, filename=filename, audio_key=f"lectures/{lecture.id}/parts/0-{filename}"))
    await db.commit()
    await tasks.defer(tasks.import_lecture, str(lecture.id), url=url)
    return LectureRef(id=lecture.id, title=lecture.title)


@router.get("/lectures/{lecture_id}", response_model=s.TranscriptDetails)
async def get_lecture(lecture_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    lecture = await owned_lecture(db, lecture_id, user)
    parts = list((await db.execute(select(LecturePart).where(LecturePart.lecture_id == lecture_id).order_by(LecturePart.n))).scalars())
    units = list((await db.execute(select(Unit).where(Unit.lecture_id == lecture_id).order_by(Unit.n))).scalars())
    return s.TranscriptDetails(
        id=lecture.id,
        course_id=lecture.course_id,
        title=lecture.title,
        status=LectureStatus(lecture.status),
        error=lecture.error,
        language=lecture.language,
        audio_url=media_url(parts[0].audio_key) if parts else "",
        duration_seconds=int(lecture.duration),
        parts=[s.LecturePart(n=p.n, filename=p.filename, offset=p.offset, duration=p.duration, audio_url=media_url(p.audio_key)) for p in parts],
        transcript_segments=[s.TranscriptSegment(start=u.start, end=u.end, text_original=u.text_de, text_translated=u.text_en) for u in units],
    )


@router.get("/lectures/{lecture_id}/transcript.txt", response_class=PlainTextResponse, responses={200: {"content": {"text/plain": {}}}})
async def download_transcript(
    lecture_id: uuid.UUID,
    version: TranscriptVersion = Query(TranscriptVersion.original, description="original (German), translation (English) or both"),
    timestamps: bool = Query(True, description="prefix each sentence with its time in the lecture"),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """The transcript as a UTF-8 text file."""
    lecture = await owned_lecture(db, lecture_id, user)
    units = list((await db.execute(select(Unit).where(Unit.lecture_id == lecture_id).order_by(Unit.n))).scalars())
    if not units:
        raise HTTPException(409, "The transcript is not ready yet.")
    if lecture.language == "en" and version is not TranscriptVersion.original:
        raise HTTPException(409, "The lecture is in English: there is only the original transcript.")
    parts = list((await db.execute(select(LecturePart).where(LecturePart.lecture_id == lecture_id).order_by(LecturePart.n))).scalars())
    body = transcript_text(
        title=lecture.title,
        date=lecture.date,
        duration=lecture.duration,
        parts=[(p.filename, p.offset) for p in parts],
        lines=[Line(u.start, u.text_de, u.text_en) for u in units],
        version=version,
        timestamps=timestamps,
        language=lecture.language or "de",
    )
    name = f"{lecture.title} - {version.value}.txt"
    ascii_name = re.sub(r"[^A-Za-z0-9._ -]+", "_", name)
    return PlainTextResponse(
        body,
        headers={"Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name, safe='')}"},
    )


@router.delete("/lectures/{lecture_id}", status_code=204)
async def delete_lecture(lecture_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    lecture = await owned_lecture(db, lecture_id, user)
    await db.delete(lecture)
    await db.commit()
    storage.delete_prefix(f"lectures/{lecture_id}/")


@router.get("/lectures/{lecture_id}/summary", response_model=LectureSummary)
async def get_summary(lecture_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    l = await owned_lecture(db, lecture_id, user)
    return LectureSummary(
        id=l.id, title=l.title, summary=l.summary or "", status=LectureStatus(l.status),
        duration_seconds=int(l.duration), date=l.date, language=l.language,
    )
