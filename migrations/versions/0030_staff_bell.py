"""what staff saw of their To do list, and the mornings they were emailed

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0030'
down_revision: Union[str, None] = '0029'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('seentodo',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('item', sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id', 'item'),
    )
    op.create_table('morningemail',
        sa.Column('day', sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint('day'),
    )


def downgrade() -> None:
    op.drop_table('morningemail')
    op.drop_table('seentodo')
