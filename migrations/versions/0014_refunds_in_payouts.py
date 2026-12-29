"""refunds in payouts

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-29

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0014'
down_revision: Union[str, None] = '0013'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('refund', sa.Column('payout_id', sa.Uuid(), nullable=True))
    op.add_column('payout', sa.Column('refunds', sa.BigInteger(), nullable=False, server_default='0'))
    op.alter_column('payout', 'refunds', server_default=None)
    # Earlier payouts took refunds from what was left over. Give each refund its payout:
    # the first one after it was made that also covers its payment
    op.execute('''
        update refund set payout_id = (
            select payout.id from payout
            join payment on payment.id = refund.payment_id
            join payout covers on covers.id = payment.payout_id
            where payout.merchant_id = refund.merchant_id
            and payout.created_at >= greatest(refund.created_at, covers.created_at)
            and (refund.status <> 'FAILED' or refund.completed_at > payout.created_at)
            order by payout.created_at limit 1
        )
    ''')
    op.drop_constraint('payout_amount', 'payout')
    op.execute('''
        update payout set refunds = made.total, left_over = left_over + made.total
        from (select payout_id, sum(amount) as total from refund group by payout_id) made
        where made.payout_id = payout.id
    ''')
    op.create_check_constraint('payout_amount', 'payout', 'amount > 0 and amount = sales - fees - refunds - held_back + released + left_over')
    op.create_foreign_key('refund_payout_id_fkey', 'refund', 'payout', ['payout_id'], ['id'], deferrable=True, initially='DEFERRED')
    op.create_index('ix_refund_merchant_id_created_at', 'refund', ['merchant_id', 'created_at'])
    op.create_index('ix_refund_failed', 'refund', ['merchant_id', 'completed_at'], postgresql_where=sa.text("status = 'FAILED'"))
    op.create_index('ix_refund_payout_id', 'refund', ['payout_id'], postgresql_where=sa.text('payout_id is not null'))
    op.create_index('ix_refund_not_in_a_payout', 'refund', ['merchant_id'], postgresql_where=sa.text("status != 'FAILED' and payout_id is null"))


def downgrade() -> None:
    op.drop_constraint('payout_amount', 'payout')
    op.execute('update payout set left_over = left_over - refunds')
    op.create_check_constraint('payout_amount', 'payout', 'amount > 0 and amount = sales - fees - held_back + released + left_over')
    op.drop_index('ix_refund_not_in_a_payout', table_name='refund')
    op.drop_index('ix_refund_payout_id', table_name='refund')
    op.drop_index('ix_refund_failed', table_name='refund')
    op.drop_index('ix_refund_merchant_id_created_at', table_name='refund')
    op.drop_constraint('refund_payout_id_fkey', 'refund')
    op.drop_column('payout', 'refunds')
    op.drop_column('refund', 'payout_id')
