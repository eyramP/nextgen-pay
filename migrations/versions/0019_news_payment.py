"""the payment a notification opens

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0019'
down_revision: Union[str, None] = '0018'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('newsitem', sa.Column('payment_id', sa.Uuid(), nullable=True))
    # Those that are already in the list
    op.execute("update newsitem set payment_id = about where event = 'payment_received'")
    op.execute(
        "update newsitem set payment_id = refund.payment_id from refund "
        "where event = 'refund_failed' and refund.id = about"
    )


def downgrade() -> None:
    op.drop_column('newsitem', 'payment_id')
