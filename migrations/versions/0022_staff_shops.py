"""log lines about shops, and notes that staff write about them

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0022'
down_revision: Union[str, None] = '0021'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEVER_CHANGES = """
create function shopnote_never_changes() returns trigger language plpgsql as $$
begin
    raise exception 'Notes cannot be changed';
end $$
"""


def upgrade() -> None:
    op.add_column('activity', sa.Column('merchant_id', sa.Uuid(), nullable=True))
    op.add_column('activity', sa.Column('detail', sa.String(length=200), nullable=True))
    op.create_foreign_key('activity_merchant_id_fkey', 'activity', 'merchant', ['merchant_id'], ['id'])
    op.create_index(op.f('ix_activity_merchant_id'), 'activity', ['merchant_id'], unique=False)
    op.create_table('shopnote',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('merchant_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('text', sa.String(length=1000), nullable=False),
    sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['merchant_id'], ['merchant.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_shopnote_merchant_id'), 'shopnote', ['merchant_id'], unique=False)
    op.execute(NEVER_CHANGES)
    op.execute(
        'create trigger never_changes before update or delete or truncate on shopnote '
        'for each statement execute function shopnote_never_changes()'
    )


def downgrade() -> None:
    op.drop_table('shopnote')
    op.execute('drop function shopnote_never_changes')
    op.drop_index(op.f('ix_activity_merchant_id'), table_name='activity')
    op.drop_column('activity', 'detail')
    op.drop_column('activity', 'merchant_id')
