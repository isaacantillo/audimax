"""detect the language of existing lectures

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-06 13:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.services.language import detect


# revision identifiers, used by Alembic.
revision: str = '0008'
down_revision: Union[str, Sequence[str], None] = '0007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """0005 marked every processed lecture German. Detect each one from its transcript instead (the same
    check new lectures get); an English lecture loses its English-to-English "translation"."""
    conn = op.get_bind()
    lectures = conn.execute(sa.text("SELECT id, language FROM lectures WHERE language IS NOT NULL")).all()
    for lecture_id, current in lectures:
        text = " ".join(conn.execute(sa.text("SELECT text_de FROM units WHERE lecture_id = :id"), {"id": lecture_id}).scalars())
        guess = conn.execute(
            sa.text("SELECT transcript->>'language' FROM lecture_parts WHERE lecture_id = :id AND n = 0"), {"id": lecture_id}
        ).scalar()
        language = detect(text, guess)
        if language == current:
            continue
        conn.execute(sa.text("UPDATE lectures SET language = :lang WHERE id = :id"), {"lang": language, "id": lecture_id})
        if language == "en":
            conn.execute(sa.text("UPDATE units SET text_en = NULL WHERE lecture_id = :id"), {"id": lecture_id})


def downgrade() -> None:
    """Nothing to undo: the detected languages are correct."""
