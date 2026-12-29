"""requests for an exact amount

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-29

"""
from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0006'
down_revision: Union[str, None] = '0005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'amountrequest',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('merchant_id', sa.Uuid(), nullable=False),
        sa.Column('created_by', sa.Uuid(), nullable=True),
        sa.Column('code', sqlmodel.sql.sqltypes.AutoString(length=12), nullable=False),
        sa.Column('amount', sa.BigInteger(), nullable=False),
        sa.Column('note', sqlmodel.sql.sqltypes.AutoString(length=140), nullable=False),
        sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('expires_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('cancelled_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint('amount > 0', name='amountrequest_amount'),
        sa.ForeignKeyConstraint(['created_by'], ['user.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchant.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )
    op.create_index('ix_amountrequest_merchant_id_created_at', 'amountrequest', ['merchant_id', 'created_at', 'id'])
    op.add_column('payment', sa.Column('request_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('payment_request_id_fkey', 'payment', 'amountrequest', ['request_id'], ['id'])
    op.create_index('ix_payment_request_id', 'payment', ['request_id'], postgresql_where=sa.text('request_id is not null'))
    op.create_index('payment_one_attempt_at_a_time', 'payment', ['request_id'], unique=True, postgresql_where=sa.text("status = 'PENDING'"))


def downgrade() -> None:
    op.drop_index('payment_one_attempt_at_a_time', table_name='payment')
    op.drop_index('ix_payment_request_id', table_name='payment')
    op.drop_constraint('payment_request_id_fkey', 'payment')
    op.drop_column('payment', 'request_id')
    op.drop_table('amountrequest')
