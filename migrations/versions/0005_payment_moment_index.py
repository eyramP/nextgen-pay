"""index for payments by when they finished

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-29

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0005'
down_revision: Union[str, None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        'ix_payment_merchant_id_moment',
        'payment',
        ['merchant_id', sa.text('coalesce(completed_at, created_at)')],
    )


def downgrade() -> None:
    op.drop_index('ix_payment_merchant_id_moment', table_name='payment')
