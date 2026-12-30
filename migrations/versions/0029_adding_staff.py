"""adding staff and changing roles with a second person

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0029'
down_revision: Union[str, None] = '0028'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column('staffchange', 'merchant_id', nullable=True)
    op.add_column('staffchange', sa.Column('about_user_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('staffchange_about_user_id_fkey', 'staffchange', 'user', ['about_user_id'], ['id'])
    op.create_index(op.f('ix_staffchange_about_user_id'), 'staffchange', ['about_user_id'], unique=False)


def downgrade() -> None:
    # The older version only knows requests about shops. What was approved stays, and is in the log
    op.execute("delete from staffchange where kind in ('colleague', 'role')")
    op.drop_index(op.f('ix_staffchange_about_user_id'), table_name='staffchange')
    op.drop_constraint('staffchange_about_user_id_fkey', 'staffchange')
    op.drop_column('staffchange', 'about_user_id')
    op.alter_column('staffchange', 'merchant_id', nullable=False)
