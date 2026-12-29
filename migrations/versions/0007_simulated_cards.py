"""simulated cards

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-29

"""
from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0007'
down_revision: Union[str, None] = '0006'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("alter type channel add value if not exists 'CARD'")
    op.execute("alter type failurereason add value if not exists 'CANCELLED'")
    for table in ('payment', 'simulatorcharge'):
        op.add_column(table, sa.Column('card_brand', sqlmodel.sql.sqltypes.AutoString(length=20), nullable=True))
        op.add_column(table, sa.Column('card_last4', sqlmodel.sql.sqltypes.AutoString(length=4), nullable=True))
    op.alter_column('payment', 'customer_phone', nullable=True)
    # Names the old values, because a new one can't be used before it is committed
    op.create_check_constraint('payment_customer', 'payment', "(channel in ('MTN', 'TELECEL', 'AT')) = (customer_phone is not null)")
    op.create_check_constraint('payment_card_last4', 'payment', "card_last4 ~ '^[0-9]{4}$'")
    op.add_column('simulatorcharge', sa.Column('card', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column('simulatorcharge', 'card', server_default=None)


def downgrade() -> None:
    # Checked first, so nothing is half undone. The two new values stay in their
    # types: Postgres can't remove one, and the older version never uses them
    db = op.get_bind()
    if db.execute(sa.text('select 1 from payment where customer_phone is null limit 1')).first():
        raise RuntimeError('There are card payments, which the older version cannot show')
    op.drop_column('simulatorcharge', 'card')
    op.drop_constraint('payment_card_last4', 'payment')
    op.drop_constraint('payment_customer', 'payment')
    op.alter_column('payment', 'customer_phone', nullable=False)
    for table in ('simulatorcharge', 'payment'):
        op.drop_column(table, 'card_last4')
        op.drop_column(table, 'card_brand')
