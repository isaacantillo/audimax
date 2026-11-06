"""Queue tasks: each runs one pipeline stage and defers the next one.

Tasks of the same lecture share a `lock`, so they run one at a time."""

import uuid

import procrastinate

from app.jobs import pipeline as p
from app.jobs.queue import task_queue

RETRY = procrastinate.RetryStrategy(max_attempts=2, wait=30)


async def defer(task, lecture_id: str, **kwargs) -> None:
    await task.configure(lock=lecture_id).defer_async(lecture_id=lecture_id, **kwargs)


# `**_` accepts the `english=` argument that old queued jobs still carry, so they can retry.


@task_queue.task(name="import_lecture", queue="transcribe", retry=RETRY)
async def import_lecture(lecture_id: str, url: str) -> None:
    await p.run_import(uuid.UUID(lecture_id), url)
    await defer(transcribe_lecture, lecture_id)


@task_queue.task(name="transcribe_lecture", queue="transcribe", retry=RETRY)
async def transcribe_lecture(lecture_id: str, **_: object) -> None:
    await p.run_transcribe(uuid.UUID(lecture_id))
    await defer(translate_lecture, lecture_id)


@task_queue.task(name="translate_lecture", queue="llm", retry=RETRY)
async def translate_lecture(lecture_id: str, **_: object) -> None:
    await p.run_translate(uuid.UUID(lecture_id))
    await defer(summarize_lecture, lecture_id)


@task_queue.task(name="summarize_lecture", queue="llm", retry=RETRY)
async def summarize_lecture(lecture_id: str, **_: object) -> None:
    await p.run_summary(uuid.UUID(lecture_id))
