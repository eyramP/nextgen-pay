"""change the payout account

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-29

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0012'
down_revision: Union[str, None] = '0011'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('payoutaccount', sa.Column('starts_at', postgresql.TIMESTAMP(timezone=True), nullable=True))
    op.add_column('payoutaccount', sa.Column('ended_at', postgresql.TIMESTAMP(timezone=True), nullable=True))
    op.drop_index('payoutaccount_one_in_use', table_name='payoutaccount')
    op.create_index('payoutaccount_one_in_use', 'payoutaccount', ['merchant_id'], unique=True, postgresql_where=sa.text('confirmed_at is not null and ended_at is null and starts_at is null'))
    op.create_index('payoutaccount_one_change', 'payoutaccount', ['merchant_id'], unique=True, postgresql_where=sa.text('ended_at is null and starts_at is not null'))
    op.create_check_constraint('payoutaccount_draft', 'payoutaccount', 'confirmed_at is not null or (starts_at is null and ended_at is null)')


def downgrade() -> None:
    # Checked first, so nothing is half undone
    db = op.get_bind()
    if db.execute(sa.text('select 1 from payoutaccount where starts_at is not null or ended_at is not null limit 1')).first():
        raise RuntimeError('There are changed payout accounts, and the older version allows only one for each shop')
    op.drop_constraint('payoutaccount_draft', 'payoutaccount')
    op.drop_index('payoutaccount_one_change', table_name='payoutaccount')
    op.drop_index('payoutaccount_one_in_use', table_name='payoutaccount')
    op.create_index('payoutaccount_one_in_use', 'payoutaccount', ['merchant_id'], unique=True, postgresql_where=sa.text('confirmed_at is not null'))
    op.drop_column('payoutaccount', 'ended_at')
    op.drop_column('payoutaccount', 'starts_at')
