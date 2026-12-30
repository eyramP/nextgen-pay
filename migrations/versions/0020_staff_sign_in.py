"""authenticator apps for staff, and the log of what staff do

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0020'
down_revision: Union[str, None] = '0019'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEVER_CHANGES = """
create function activity_never_changes() returns trigger language plpgsql as $$
begin
    raise exception 'The activity log cannot be changed';
end $$
"""


def upgrade() -> None:
    op.create_table('authenticator',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('secret', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=False),
    sa.Column('confirmed_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
    sa.Column('last_step', sa.BigInteger(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ),
    sa.PrimaryKeyConstraint('user_id')
    )
    op.create_table('backupcode',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('code_hash', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
    sa.Column('used_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_backupcode_user_id'), 'backupcode', ['user_id'], unique=False)
    op.create_table('activity',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('event', sqlmodel.sql.sqltypes.AutoString(length=40), nullable=False),
    sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_activity_user_id'), 'activity', ['user_id'], unique=False)
    op.execute(NEVER_CHANGES)
    op.execute(
        'create trigger never_changes before update or delete or truncate on activity '
        'for each statement execute function activity_never_changes()'
    )
    # From now on staff need their app to sign in
    op.execute(
        'update usersession set revoked_at = now() from "user" '
        'where user_id = "user".id and staff_role is not null and revoked_at is null'
    )


def downgrade() -> None:
    op.drop_table('activity')
    op.execute('drop function activity_never_changes')
    op.drop_table('backupcode')
    op.drop_table('authenticator')
