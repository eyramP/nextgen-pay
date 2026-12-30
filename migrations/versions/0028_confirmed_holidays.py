"""confirmed holidays

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

# revision identifiers, used by Alembic.
revision: str = '0028'
down_revision: Union[str, None] = '0027'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'holidayyear',
        sa.Column('year', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('confirmed_at', pg.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('confirmed_by', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['confirmed_by'], ['user.id']),
        sa.PrimaryKeyConstraint('year'),
    )


def downgrade() -> None:
    op.drop_table('holidayyear')
