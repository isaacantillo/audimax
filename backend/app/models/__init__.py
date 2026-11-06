# Import every model so Alembic's autogenerate sees them on Base.metadata.
from app.models.content import (
    Course,
    Lecture,
    LecturePart,
    Unit,
)
from app.models.user import AuthSession, User

__all__ = ["AuthSession", "Course", "Lecture", "LecturePart", "Unit", "User"]
