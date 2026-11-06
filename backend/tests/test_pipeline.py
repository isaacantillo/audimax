from sqlalchemy import select

from app.db import SessionLocal
from app.jobs import pipeline as p
from app.models import Lecture, LecturePart, Unit


async def lecture_row(lecture_id) -> Lecture:
    async with SessionLocal() as db:
        return await db.get(Lecture, lecture_id)  # type: ignore[return-value]


async def run_original(lecture_id):
    await p.run_transcribe(lecture_id)
    await p.run_translate(lecture_id)
    await p.run_summary(lecture_id)


async def test_original_pipeline_joins_parts_on_one_timeline(lecture_id):
    await p.run_transcribe(lecture_id)
    async with SessionLocal() as db:
        parts = list((await db.execute(select(LecturePart).order_by(LecturePart.n))).scalars())
        assert parts[0].offset == 0
        assert abs(parts[1].offset - parts[0].duration) < 0.01
        assert abs((await db.get(Lecture, lecture_id)).duration - 70) < 1  # type: ignore[union-attr]

    await p.run_translate(lecture_id)
    async with SessionLocal() as db:
        units = list((await db.execute(select(Unit).order_by(Unit.n))).scalars())
        offset = parts[1].offset
    assert len(units) > 10, "sentences were not split"
    assert [u.n for u in units] == list(range(len(units)))
    assert all(a.start <= b.start for a, b in zip(units, units[1:]))
    assert all(u.text_en.startswith("[EN]") for u in units)
    # A sentence cut off at the end of recording 1 continues into recording 2.
    assert any(u.start < offset < u.end for u in units)

    await p.run_summary(lecture_id)
    lecture = await lecture_row(lecture_id)
    assert lecture.status == "ready"
    assert "Stub summary" in lecture.summary


async def test_failure_marks_the_lecture_with_the_reason(lecture_id, monkeypatch):
    async def boom(path):
        raise RuntimeError("provider returned 400")

    monkeypatch.setattr(p, "atranscribe", boom)
    try:
        await p.run_transcribe(lecture_id)
    except RuntimeError:
        pass
    lecture = await lecture_row(lecture_id)
    assert lecture.status == "failed" and "provider returned 400" in lecture.error
