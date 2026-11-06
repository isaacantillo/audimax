"""drop the English version

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-06 14:00:00

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '0006'
down_revision: Union[str, Sequence[str], None] = '0005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """The English re-told lecture is gone: transcript, translation and summary are what a lecture has.
    Lectures that were in (or had finished, or had failed at) the English step are just ready; the
    step's tables and queued jobs go. Irreversible: the English texts are deleted."""
    op.execute(
        "UPDATE lectures SET status = 'ready', error = NULL "
        "WHERE status IN ('chunking', 'scripting', 'english_ready') "
        "OR (status = 'failed' AND (error LIKE 'run_english%' OR error LIKE 'run_voice%' OR error LIKE 'run_assemble%'))"
    )
    op.execute("DELETE FROM procrastinate_jobs WHERE task_name LIKE 'english\\_%' AND id NOT IN "
               "(SELECT job_id FROM procrastinate_periodic_defers WHERE job_id IS NOT NULL)")
    op.drop_table('paragraphs')
    op.drop_table('chunks')
    op.drop_table('glossary_terms')


def downgrade() -> None:
    raise NotImplementedError("The English version was removed; its data cannot be restored.")
