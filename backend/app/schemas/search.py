import uuid
from app.schemas.base import ApiModel


class SearchHit(ApiModel):
    lecture_id: uuid.UUID
    lecture_title: str
    course_id: uuid.UUID
    start: float  # seconds on the lecture timeline
    text: str  # the sentence as spoken
    text_translated: str | None  # its English translation (None for an English lecture)


class SearchResponse(ApiModel):
    query: str
    hits: list[SearchHit]
    truncated: bool  # more matches exist than were returned
