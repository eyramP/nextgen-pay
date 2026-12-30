"""money checks

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-29

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0015'
down_revision: Union[str, None] = '0014'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'moneycheck',
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('provider', sa.String(length=20), nullable=False),
        sa.Column('checked_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('held', sa.BigInteger(), nullable=False),
        sa.Column('recorded', sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint('day', 'provider'),
    )


def downgrade() -> None:
    op.drop_table('moneycheck')
