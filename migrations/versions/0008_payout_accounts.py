"""payout accounts

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-29

"""
from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0008'
down_revision: Union[str, None] = '0007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'payoutaccount',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('merchant_id', sa.Uuid(), nullable=False),
        sa.Column('created_by', sa.Uuid(), nullable=True),
        sa.Column('institution', sqlmodel.sql.sqltypes.AutoString(length=20), nullable=False),
        sa.Column('number', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
        sa.Column('holder_name', sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column('provider', sqlmodel.sql.sqltypes.AutoString(length=20), nullable=False),
        sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('confirmed_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column('code_hash', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column('code_expires_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column('code_attempts', sa.Integer(), nullable=False),
        sa.CheckConstraint("number ~ '^[0-9]{10,16}$'", name='payoutaccount_number'),
        sa.ForeignKeyConstraint(['created_by'], ['user.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchant.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_payoutaccount_merchant_id', 'payoutaccount', ['merchant_id'])
    op.create_index('payoutaccount_one_in_use', 'payoutaccount', ['merchant_id'], unique=True, postgresql_where=sa.text('confirmed_at is not null'))


def downgrade() -> None:
    op.drop_table('payoutaccount')
