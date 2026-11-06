import enum


class LectureStatus(str, enum.Enum):
    """Original lecture: [downloading ->] uploaded -> transcribing -> transcribed -> translating -> summarizing -> ready.
    `failed` can follow any of them."""

    downloading = "downloading"  # imported from a link: fetching the stream
    uploaded = "uploaded"
    transcribing = "transcribing"
    transcribed = "transcribed"
    translating = "translating"
    summarizing = "summarizing"
    ready = "ready"
    failed = "failed"


IDLE_STATUSES = {LectureStatus.ready, LectureStatus.failed}
