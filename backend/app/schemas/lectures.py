import datetime
import uuid

from app.schemas.base import ApiModel

from .enums import LectureStatus


class Lecture(ApiModel):
    id: uuid.UUID
    title: str


class LectureSummary(Lecture):
    summary: str
    status: LectureStatus = LectureStatus.ready
    duration_seconds: int = 0
    date: datetime.date | None = None
    language: str | None = None  # "de" | "en"; None until transcribed


class TranscriptSegment(ApiModel):
    start: float
    end: float
    text_original: str
    text_translated: str | None


class LecturePart(ApiModel):
    """One recording of the lecture. `offset` places it on the shared timeline."""

    n: int
    filename: str
    offset: float
    duration: float
    audio_url: str


class TranscriptDetails(ApiModel):
    id: uuid.UUID
    course_id: uuid.UUID
    title: str
    status: LectureStatus
    error: str | None = None
    language: str | None = None  # "de" | "en"; an English lecture has no translation
    audio_url: str  # first recording; see `parts` for all of them
    duration_seconds: int
    parts: list[LecturePart]
    transcript_segments: list[TranscriptSegment]
