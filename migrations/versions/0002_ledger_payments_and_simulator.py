"""ledger payments and simulator

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-29 12:54:51.790093

"""
from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


failure_reason = postgresql.ENUM(
    'DECLINED', 'INSUFFICIENT_FUNDS', 'NO_ANSWER', 'NOT_SENT',
    name='failurereason', create_type=False,
)
merchant_kind = postgresql.ENUM(
    'INDIVIDUAL', 'BUSINESS', name='merchantkind', create_type=False
)

LEDGER_TABLES = ('ledgeraccount', 'ledgertransaction', 'ledgerentry')

# Checked when the money is committed, whatever code or person wrote it
MUST_BALANCE = """
create function ledger_must_balance() returns trigger language plpgsql as $$
declare
    checked bigint;
begin
    if tg_table_name = 'ledgertransaction' then
        checked := new.id;
    else
        checked := new.transaction_id;
    end if;
    if (select coalesce(sum(amount), 0) <> 0 or count(*) < 2
        from ledgerentry where transaction_id = checked) then
        raise exception 'Ledger transaction % does not balance', checked;
    end if;
    return null;
end $$
"""

NEVER_CHANGES = """
create function ledger_never_changes() returns trigger language plpgsql as $$
begin
    raise exception 'The ledger cannot be changed. Record a new transaction instead';
end $$
"""


def upgrade() -> None:
    failure_reason.create(op.get_bind())
    merchant_kind.create(op.get_bind())
    op.create_table('ledgertransaction',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('key', sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
    sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('key')
    )
    op.create_table('simulatorcharge',
    sa.Column('reference', sa.Uuid(), nullable=False),
    sa.Column('amount', sa.BigInteger(), nullable=False),
    sa.Column('failure', failure_reason, nullable=True),
    sa.Column('answered_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('reference')
    )
    op.create_table('ledgeraccount',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('code', sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
    sa.Column('kind', sa.Enum('PROVIDER', 'MERCHANT', 'FEES', name='accountkind'), nullable=False),
    sa.Column('merchant_id', sa.Uuid(), nullable=True),
    sa.ForeignKeyConstraint(['merchant_id'], ['merchant.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code')
    )
    op.create_table('payment',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('merchant_id', sa.Uuid(), nullable=False),
    sa.Column('requested_by', sa.Uuid(), nullable=True),
    sa.Column('idempotency_key', sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
    sa.Column('amount', sa.BigInteger(), nullable=False),
    sa.Column('fee', sa.BigInteger(), nullable=False),
    sa.Column('channel', sa.Enum('MTN', 'TELECEL', 'AT', name='channel'), nullable=False),
    sa.Column('customer_phone', sqlmodel.sql.sqltypes.AutoString(length=12), nullable=False),
    sa.Column('description', sqlmodel.sql.sqltypes.AutoString(length=140), nullable=False),
    sa.Column('status', sa.Enum('PENDING', 'PAID', 'FAILED', name='paymentstatus'), nullable=False),
    sa.Column('failure_reason', failure_reason, nullable=True),
    sa.Column('provider', sqlmodel.sql.sqltypes.AutoString(length=20), nullable=False),
    sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
    sa.Column('completed_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
    sa.Column('next_check_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
    sa.CheckConstraint('amount > 0', name='payment_amount'),
    sa.CheckConstraint('fee between 0 and amount', name='payment_fee'),
    sa.ForeignKeyConstraint(['merchant_id'], ['merchant.id'], ),
    sa.ForeignKeyConstraint(['requested_by'], ['user.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('merchant_id', 'idempotency_key')
    )
    op.create_index('ix_payment_merchant_id_created_at', 'payment', ['merchant_id', 'created_at', 'id'], unique=False)
    op.create_index('ix_payment_next_check_at', 'payment', ['next_check_at'], unique=False, postgresql_where=sa.text("status = 'PENDING'"))
    op.create_table('ledgerentry',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('transaction_id', sa.BigInteger(), nullable=False),
    sa.Column('account_id', sa.BigInteger(), nullable=False),
    sa.Column('amount', sa.BigInteger(), nullable=False),
    sa.CheckConstraint('amount <> 0', name='ledgerentry_amount'),
    sa.ForeignKeyConstraint(['account_id'], ['ledgeraccount.id'], ),
    sa.ForeignKeyConstraint(['transaction_id'], ['ledgertransaction.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_ledgerentry_account_id'), 'ledgerentry', ['account_id'], unique=False)
    op.create_index(op.f('ix_ledgerentry_transaction_id'), 'ledgerentry', ['transaction_id'], unique=False)
    # Merchants from before this start with an individual seller's terms
    op.add_column('merchant', sa.Column('kind', merchant_kind, nullable=False, server_default='INDIVIDUAL'))
    op.add_column('merchant', sa.Column('fee_bps', sa.Integer(), nullable=False, server_default='195'))
    op.add_column('merchant', sa.Column('payment_limit', sa.BigInteger(), nullable=False, server_default='100000'))
    op.add_column('merchant', sa.Column('daily_limit', sa.BigInteger(), nullable=False, server_default='500000'))
    for name in ('kind', 'fee_bps', 'payment_limit', 'daily_limit'):
        op.alter_column('merchant', name, server_default=None)
    op.create_check_constraint('merchant_fee_bps', 'merchant', 'fee_bps between 0 and 10000')
    op.create_check_constraint('merchant_limits', 'merchant', 'payment_limit > 0 and daily_limit > 0')

    op.execute(MUST_BALANCE)
    op.execute(NEVER_CHANGES)
    for table in ('ledgertransaction', 'ledgerentry'):
        op.execute(
            f'create constraint trigger must_balance after insert on {table} '
            'deferrable initially deferred '
            'for each row execute function ledger_must_balance()'
        )
    for table in LEDGER_TABLES:
        op.execute(
            f'create trigger never_changes before update or delete or truncate on {table} '
            'for each statement execute function ledger_never_changes()'
        )


def downgrade() -> None:
    op.drop_constraint('merchant_limits', 'merchant')
    op.drop_constraint('merchant_fee_bps', 'merchant')
    op.drop_column('merchant', 'daily_limit')
    op.drop_column('merchant', 'payment_limit')
    op.drop_column('merchant', 'fee_bps')
    op.drop_column('merchant', 'kind')
    op.drop_index(op.f('ix_ledgerentry_transaction_id'), table_name='ledgerentry')
    op.drop_index(op.f('ix_ledgerentry_account_id'), table_name='ledgerentry')
    op.drop_table('ledgerentry')
    op.drop_index('ix_payment_next_check_at', table_name='payment', postgresql_where=sa.text("status = 'PENDING'"))
    op.drop_index('ix_payment_merchant_id_created_at', table_name='payment')
    op.drop_table('payment')
    op.drop_table('ledgeraccount')
    op.drop_table('simulatorcharge')
    op.drop_table('ledgertransaction')
    op.execute('drop function ledger_must_balance')
    op.execute('drop function ledger_never_changes')
    for name in ('accountkind', 'channel', 'failurereason', 'merchantkind', 'paymentstatus'):
        op.execute(f'drop type {name}')
