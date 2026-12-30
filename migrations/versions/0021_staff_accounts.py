"""signing out staff by itself, and log lines about a colleague

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0021'
down_revision: Union[str, None] = '0020'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Empty for staff who are signed in now, so they sign in once more
    op.add_column('usersession', sa.Column('used_at', postgresql.TIMESTAMP(timezone=True), nullable=True))
    op.alter_column('activity', 'user_id', nullable=True)
    op.add_column('activity', sa.Column('about_user_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('activity_about_user_id_fkey', 'activity', 'user', ['about_user_id'], ['id'])
    op.create_index(op.f('ix_activity_about_user_id'), 'activity', ['about_user_id'], unique=False)
    op.create_index(op.f('ix_activity_created_at'), 'activity', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_activity_created_at'), table_name='activity')
    op.drop_index(op.f('ix_activity_about_user_id'), table_name='activity')
    # user_id may stay empty, because lines made on the server can't be changed or deleted
    op.drop_column('activity', 'about_user_id')
    op.drop_column('usersession', 'used_at')
