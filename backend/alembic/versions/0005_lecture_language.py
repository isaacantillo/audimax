"""lecture language and auto title

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-06 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0005'
down_revision: Union[str, Sequence[str], None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """The spoken language (detected after transcription; existing lectures are German), and whether the
    title is a placeholder to be replaced by one written from the content."""
    op.add_column('lectures', sa.Column('language', sa.String(length=8), nullable=True))
    op.execute("UPDATE lectures SET language = 'de' WHERE status NOT IN ('downloading', 'uploaded', 'transcribing', 'transcribed')")
    op.add_column('lectures', sa.Column('title_auto', sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('lectures', 'title_auto')
    op.drop_column('lectures', 'language')
