"""connection ssl mode

Revision ID: 3c1f7a9e5b42
Revises: eb0c49b104cf
Create Date: 2026-12-03 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3c1f7a9e5b42'
down_revision: Union[str, Sequence[str], None] = 'eb0c49b104cf'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('connections', sa.Column('ssl_mode', sa.String(length=20), nullable=True))
    # "prefer" is what asyncpg already did for these rows, so behaviour doesn't change.
    op.execute("UPDATE connections SET ssl_mode = 'prefer' WHERE dialect = 'postgres'")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('connections', 'ssl_mode')
