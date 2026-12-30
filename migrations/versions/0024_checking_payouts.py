"""checking large payouts

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0024'
down_revision: Union[str, None] = '0023'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("alter type payoutfailure add value if not exists 'REFUSED'")
    op.add_column('payout', sa.Column('sent_at', postgresql.TIMESTAMP(timezone=True), nullable=True))
    # Until now they were sent as soon as they were made, or not at all. As text, because a
    # new database gets this status in the same transaction
    op.execute("update payout set sent_at = created_at where status::text <> 'WAITING'")
    op.add_column('merchant', sa.Column('pause_by_check', sa.Boolean(), server_default='false', nullable=False))
    op.create_table('payoutapproval',
    sa.Column('payout_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('account_id', sa.Uuid(), nullable=False),
    sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['payout_id'], ['payout.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ),
    sa.ForeignKeyConstraint(['account_id'], ['payoutaccount.id'], ),
    sa.PrimaryKeyConstraint('payout_id', 'user_id', 'account_id')
    )


def downgrade() -> None:
    op.drop_table('payoutapproval')
    op.drop_column('merchant', 'pause_by_check')
    op.drop_column('payout', 'sent_at')
    # The older version knows neither of these. Postgres can't take a value out of a type
    op.execute("update payout set failure_reason = 'PROVIDER' where failure_reason::text = 'REFUSED'")
    op.execute("delete from newsitem where event = 'payout_refused'")
