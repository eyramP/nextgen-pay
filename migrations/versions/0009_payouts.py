"""payouts

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-29

"""
from datetime import date
from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0009'
down_revision: Union[str, None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# What to expect for 2027. The government confirms the days during the year, and moves
# some of them, so check these against its announcements: make holidays
HOLIDAYS_2027 = [
    (date(2027, 1, 1), "New Year's Day"),
    (date(2027, 1, 7), 'Constitution Day'),
    (date(2027, 3, 8), 'Independence Day (6 March is a Saturday)'),
    (date(2027, 3, 9), 'Eid ul-Fitr (depends on the moon)'),
    (date(2027, 3, 10), 'Shaqq Day (depends on the moon)'),
    (date(2027, 3, 26), 'Good Friday'),
    (date(2027, 3, 29), 'Easter Monday'),
    (date(2027, 5, 3), "Workers' Day (1 May is a Saturday)"),
    (date(2027, 5, 17), 'Eid ul-Adha (depends on the moon, 16 May is a Sunday)'),
    (date(2027, 7, 1), 'Republic Day'),
    (date(2027, 9, 21), "Founders' Day"),
    (date(2027, 12, 3), "Farmers' Day"),
    (date(2027, 12, 27), 'Christmas Day (25 December is a Saturday)'),
    (date(2027, 12, 28), 'Boxing Day (26 December is a Sunday)'),
]


def upgrade() -> None:
    op.execute("alter type accountkind add value if not exists 'IN_TRANSIT'")
    op.create_table(
        'payout',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('merchant_id', sa.Uuid(), nullable=False),
        sa.Column('account_id', sa.Uuid(), nullable=False),
        sa.Column('payday', sa.Date(), nullable=True),
        sa.Column('amount', sa.BigInteger(), nullable=False),
        sa.Column('sales', sa.BigInteger(), nullable=False),
        sa.Column('fees', sa.BigInteger(), nullable=False),
        sa.Column('left_over', sa.BigInteger(), nullable=False),
        sa.Column('status', sa.Enum('SENDING', 'PAID', 'FAILED', name='payoutstatus'), nullable=False),
        sa.Column('failure_reason', sa.Enum('ACCOUNT', 'PROVIDER', 'NOT_SENT', name='payoutfailure'), nullable=True),
        sa.Column('provider', sqlmodel.sql.sqltypes.AutoString(length=20), nullable=False),
        sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('completed_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column('next_check_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.CheckConstraint('amount > 0 and amount = sales - fees + left_over', name='payout_amount'),
        sa.ForeignKeyConstraint(['account_id'], ['payoutaccount.id']),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchant.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('merchant_id', 'payday'),
    )
    op.create_index('ix_payout_merchant_id_created_at', 'payout', ['merchant_id', 'created_at', 'id'])
    op.create_index('ix_payout_next_check_at', 'payout', ['next_check_at'], postgresql_where=sa.text("status = 'SENDING'"))
    op.create_table(
        'simulatorpayout',
        sa.Column('reference', sa.Uuid(), nullable=False),
        sa.Column('amount', sa.BigInteger(), nullable=False),
        sa.Column('failure', postgresql.ENUM(name='payoutfailure', create_type=False), nullable=True),
        sa.Column('answered_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('reference'),
    )
    op.create_table('payday', sa.Column('day', sa.Date(), nullable=False), sa.PrimaryKeyConstraint('day'))
    holiday = op.create_table(
        'holiday',
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('name', sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.PrimaryKeyConstraint('day'),
    )
    op.bulk_insert(holiday, [{'day': day, 'name': name} for day, name in HOLIDAYS_2027])

    op.add_column('payment', sa.Column('payout_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('payment_payout_id_fkey', 'payment', 'payout', ['payout_id'], ['id'], deferrable=True, initially='DEFERRED')
    op.create_index('ix_payment_payout_id', 'payment', ['payout_id'], postgresql_where=sa.text('payout_id is not null'))
    op.create_index('ix_payment_not_paid_out', 'payment', ['merchant_id', 'completed_at'], postgresql_where=sa.text("status = 'PAID' and payout_id is null"))


def downgrade() -> None:
    # Checked first, so nothing is half undone. The new kind of account stays in its
    # type: Postgres can't remove one, and the older version never uses it
    db = op.get_bind()
    if db.execute(sa.text('select 1 from payout limit 1')).first():
        raise RuntimeError('There are payouts, which the older version cannot show')
    op.drop_index('ix_payment_not_paid_out', table_name='payment')
    op.drop_index('ix_payment_payout_id', table_name='payment')
    op.drop_constraint('payment_payout_id_fkey', 'payment')
    op.drop_column('payment', 'payout_id')
    op.drop_table('holiday')
    op.drop_table('payday')
    op.drop_table('simulatorpayout')
    op.drop_table('payout')
    op.execute('drop type payoutfailure')
    op.execute('drop type payoutstatus')
