"""followers

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-29

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0017'
down_revision: Union[str, None] = '0016'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'follower',
        sa.Column('payment_id', sa.Uuid(), nullable=False),
        sa.Column('installation_id', sa.String(length=255), nullable=False),
        sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['payment_id'], ['payment.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('payment_id', 'installation_id'),
    )


def downgrade() -> None:
    op.drop_table('follower')
