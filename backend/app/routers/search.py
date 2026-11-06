import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import current_user
from app.db import get_session
from app.models import Course, Lecture, Unit, User
from app.schemas.search import SearchHit, SearchResponse

router = APIRouter(tags=["search"])


def _like(query: str) -> str:
    """Escape LIKE wildcards so the user's text is matched literally."""
    return "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


@router.get("/search", response_model=SearchResponse)
async def search(
    q: str = Query(min_length=2, max_length=200),
    course_id: uuid.UUID | None = None,
    limit: int = Query(40, ge=1, le=200),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """Find a word or phrase in the transcripts and their translations.

    Plain case-insensitive substring match: no AI, no cost, finds "Vererbung" inside "Mehrfachvererbung"."""
    pattern = _like(q.strip())
    order = (Lecture.date, Lecture.created_at, Lecture.id)

    units = (
        select(Unit, Lecture)
        .join(Lecture, Lecture.id == Unit.lecture_id)
        .where(Unit.text_de.ilike(pattern, escape="\\") | Unit.text_en.ilike(pattern, escape="\\"))
        .order_by(*order, Unit.n)
        .limit(limit + 1)
    )
    if not user.is_admin:
        mine = select(Course.id).where(Course.user_id == user.id)
        units = units.where(Lecture.course_id.in_(mine))
    if course_id:
        units = units.where(Lecture.course_id == course_id)

    unit_rows = (await db.execute(units)).all()
    truncated = len(unit_rows) > limit

    hits = [
        SearchHit(
            lecture_id=lecture.id, lecture_title=lecture.title, course_id=lecture.course_id,
            start=unit.start, text=unit.text_de, text_translated=unit.text_en,
        )
        for unit, lecture in unit_rows[:limit]
    ]
    return SearchResponse(query=q.strip(), hits=hits, truncated=truncated)
