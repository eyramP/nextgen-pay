"""pausing a shop, and changes that need a second person

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0023'
down_revision: Union[str, None] = '0022'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

paused = sa.Enum('NOTHING', 'PAYOUTS', 'ALL', name='paused')


def upgrade() -> None:
    op.execute("alter type kind add value if not exists 'SHOP_PAUSED'")
    paused.create(op.get_bind())
    op.add_column('merchant', sa.Column('paused', paused, server_default='NOTHING', nullable=False))
    op.add_column('merchant', sa.Column('paused_at', postgresql.TIMESTAMP(timezone=True), nullable=True))
    op.add_column('merchant', sa.Column('pause_reason', sa.String(length=500), nullable=True))
    op.add_column('merchant', sa.Column('pause_about_fraud', sa.Boolean(), server_default='false', nullable=False))
    op.alter_column('activity', 'detail', type_=sa.String(length=600))
    op.create_table('staffchange',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('merchant_id', sa.Uuid(), nullable=False),
    sa.Column('old', postgresql.JSONB(), nullable=False),
    sa.Column('new', postgresql.JSONB(), nullable=False),
    sa.Column('reason', sa.String(length=500), nullable=False),
    sa.Column('asked_by', sa.Uuid(), nullable=False),
    sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
    sa.Column('outcome', sa.String(length=20), nullable=True),
    sa.Column('closed_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
    sa.Column('answered_by', sa.Uuid(), nullable=True),
    sa.Column('answer', sa.String(length=500), nullable=True),
    sa.ForeignKeyConstraint(['merchant_id'], ['merchant.id'], ),
    sa.ForeignKeyConstraint(['asked_by'], ['user.id'], ),
    sa.ForeignKeyConstraint(['answered_by'], ['user.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_staffchange_asked_by'), 'staffchange', ['asked_by'], unique=False)
    op.create_index('one_open_change_of_a_kind', 'staffchange', ['merchant_id', 'kind'], unique=True, postgresql_where=sa.text('outcome is null'))


def downgrade() -> None:
    # The older version pays every shop again. Its log lines stay, so the column does not
    # get shorter, and Postgres can't take a value out of a type
    op.drop_table('staffchange')
    # The older version has no text for them
    op.execute("delete from newsitem where event in ('shop_paused', 'shop_continues')")
    op.drop_column('merchant', 'pause_about_fraud')
    op.drop_column('merchant', 'pause_reason')
    op.drop_column('merchant', 'paused_at')
    op.drop_column('merchant', 'paused')
    paused.drop(op.get_bind())
