import datetime
import uuid

from app.schemas.base import ApiModel


class LoginRequest(ApiModel):
    username: str
    password: str


class UserOut(ApiModel):
    id: uuid.UUID
    username: str
    is_admin: bool


class SessionOut(ApiModel):
    """A signed-in browser, and where it is used from."""

    id: uuid.UUID
    username: str
    device: str  # e.g. "Mobile Safari on iOS · iPhone"
    ip: str | None
    location: str | None
    created_at: datetime.datetime
    last_seen_at: datetime.datetime | None
    current: bool  # the session making this request

