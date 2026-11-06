"""drop API tokens

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-06 15:00:00

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '0007'
down_revision: Union[str, Sequence[str], None] = '0006'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """The phone Shortcut and its long-lived API tokens are gone: revoke every token. Browser logins stay."""
    op.execute("DELETE FROM sessions WHERE kind = 'api'")


def downgrade() -> None:
    """Nothing to restore: revoked tokens stay revoked."""
