"""changing fees and limits

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-30

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0025'
down_revision: Union[str, None] = '0024'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("alter type kind add value if not exists 'TERMS_CHANGED'")
    op.drop_constraint('merchant_limits', 'merchant')
    op.create_check_constraint('merchant_limits', 'merchant', 'payment_limit > 0 and daily_limit >= payment_limit')


def downgrade() -> None:
    op.drop_constraint('merchant_limits', 'merchant')
    op.create_check_constraint('merchant_limits', 'merchant', 'payment_limit > 0 and daily_limit > 0')
    # The older version knows none of these. Postgres can't take a value out of a type,
    # and what was approved stays in the shop and in the log
    op.execute("delete from newsitem where event in ('fee_changed', 'limits_changed')")
    op.execute("delete from staffchange where kind in ('fee', 'limits')")
