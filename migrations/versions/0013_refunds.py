"""refunds

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-29

"""
from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0013'
down_revision: Union[str, None] = '0012'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('payment', sa.Column('refunded', sa.BigInteger(), nullable=False, server_default='0'))
    op.alter_column('payment', 'refunded', server_default=None)
    op.create_check_constraint('payment_refunded', 'payment', 'refunded between 0 and amount')
    failure = postgresql.ENUM('ACCOUNT', 'PROVIDER', 'NOT_SENT', name='refundfailure', create_type=False)
    failure.create(op.get_bind())
    op.create_table(
        'refund',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('merchant_id', sa.Uuid(), nullable=False),
        sa.Column('payment_id', sa.Uuid(), nullable=False),
        sa.Column('made_by', sa.Uuid(), nullable=True),
        sa.Column('idempotency_key', sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column('amount', sa.BigInteger(), nullable=False),
        sa.Column('status', sa.Enum('SENDING', 'REFUNDED', 'FAILED', name='refundstatus'), nullable=False),
        sa.Column('failure_reason', failure, nullable=True),
        sa.Column('provider', sqlmodel.sql.sqltypes.AutoString(length=20), nullable=False),
        sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('completed_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column('next_check_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.CheckConstraint('amount > 0', name='refund_amount'),
        sa.ForeignKeyConstraint(['made_by'], ['user.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchant.id']),
        sa.ForeignKeyConstraint(['payment_id'], ['payment.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('merchant_id', 'idempotency_key'),
    )
    op.create_index('ix_refund_payment_id', 'refund', ['payment_id'])
    op.create_index('ix_refund_next_check_at', 'refund', ['next_check_at'], postgresql_where=sa.text("status = 'SENDING'"))
    op.create_table(
        'simulatorrefund',
        sa.Column('reference', sa.Uuid(), nullable=False),
        sa.Column('charge', sa.Uuid(), nullable=False),
        sa.Column('amount', sa.BigInteger(), nullable=False),
        sa.Column('failure', failure, nullable=True),
        sa.Column('answered_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('reference'),
    )


def downgrade() -> None:
    # Checked first, so nothing is half undone
    db = op.get_bind()
    if db.execute(sa.text('select 1 from refund limit 1')).first():
        raise RuntimeError('There are refunds, which the older version cannot show')
    op.drop_table('simulatorrefund')
    op.drop_table('refund')
    op.execute('drop type refundstatus')
    op.execute('drop type refundfailure')
    op.drop_constraint('payment_refunded', 'payment')
    op.drop_column('payment', 'refunded')
