"""payout problems

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-29

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0010'
down_revision: Union[str, None] = '0009'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("alter type payoutstatus add value if not exists 'WAITING'")
    op.add_column('payoutaccount', sa.Column('stopped_at', postgresql.TIMESTAMP(timezone=True), nullable=True))


def downgrade() -> None:
    # Checked first, so nothing is half undone. The older version can't read a waiting
    # payout, and would send money again to an account that can't receive it
    db = op.get_bind()
    # As text, because WAITING can't be used in the transaction that added it
    if db.execute(sa.text("select 1 from payout where status::text = 'WAITING' limit 1")).first():
        raise RuntimeError('There are payouts waiting for a check, which the older version cannot show')
    if db.execute(sa.text('select 1 from payoutaccount where stopped_at is not null limit 1')).first():
        raise RuntimeError('There are stopped payout accounts, which the older version would pay again')
    op.drop_column('payoutaccount', 'stopped_at')
