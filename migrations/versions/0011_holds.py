"""holds for new shops

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-29

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0011'
down_revision: Union[str, None] = '0010'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Payments and payouts from before have no hold
    for table, column in (('payment', 'held'), ('payout', 'held_back'), ('payout', 'released')):
        op.add_column(table, sa.Column(column, sa.BigInteger(), nullable=False, server_default='0'))
        op.alter_column(table, column, server_default=None)
    op.add_column('payment', sa.Column('held_until', postgresql.TIMESTAMP(timezone=True), nullable=True))
    op.add_column('payment', sa.Column('released_payout_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('payment_released_payout_id_fkey', 'payment', 'payout', ['released_payout_id'], ['id'], deferrable=True, initially='DEFERRED')
    op.create_check_constraint('payment_held', 'payment', 'held between 0 and amount - fee')
    op.create_check_constraint('payment_held_until', 'payment', '(held > 0) = (held_until is not null)')
    op.create_index('ix_payment_released_payout_id', 'payment', ['released_payout_id'], postgresql_where=sa.text('released_payout_id is not null'))
    op.create_index('ix_payment_held', 'payment', ['merchant_id'], postgresql_where=sa.text('held > 0 and released_payout_id is null'))
    op.drop_constraint('payout_amount', 'payout')
    op.create_check_constraint('payout_amount', 'payout', 'amount > 0 and amount = sales - fees - held_back + released + left_over')


def downgrade() -> None:
    # Checked first, so nothing is half undone. Money that is still held is no problem:
    # the older version adds it to the next payout
    db = op.get_bind()
    if db.execute(sa.text('select 1 from payout where held_back > 0 or released > 0 limit 1')).first():
        raise RuntimeError('There are payouts with held money, which the older version cannot show')
    op.drop_constraint('payout_amount', 'payout')
    op.create_check_constraint('payout_amount', 'payout', 'amount > 0 and amount = sales - fees + left_over')
    op.drop_index('ix_payment_held', table_name='payment')
    op.drop_index('ix_payment_released_payout_id', table_name='payment')
    op.drop_constraint('payment_held_until', 'payment')
    op.drop_constraint('payment_held', 'payment')
    op.drop_constraint('payment_released_payout_id_fkey', 'payment')
    op.drop_column('payment', 'released_payout_id')
    op.drop_column('payment', 'held_until')
    op.drop_column('payment', 'held')
    op.drop_column('payout', 'released')
    op.drop_column('payout', 'held_back')
