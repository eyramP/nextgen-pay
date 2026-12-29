"""exact balance and idempotency scope

Revision ID: c4e1a7d20b35
Revises: 8937b2974b96
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c4e1a7d20b35'
down_revision: Union[str, None] = '8937b2974b96'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        'bankaccount', 'balance',
        existing_type=sa.Float(),
        type_=sa.Numeric(precision=19, scale=2),
        existing_nullable=False,
        postgresql_using='round(balance::numeric, 2)',
    )
    op.drop_index('ix_idempotencykey_key', table_name='idempotencykey')
    op.create_unique_constraint(
        'uq_idempotency_user_endpoint_key', 'idempotencykey', ['user_id', 'endpoint', 'key']
    )


def downgrade() -> None:
    op.drop_constraint('uq_idempotency_user_endpoint_key', 'idempotencykey', type_='unique')
    op.create_index('ix_idempotencykey_key', 'idempotencykey', ['key'], unique=True)
    op.alter_column(
        'bankaccount', 'balance',
        existing_type=sa.Numeric(precision=19, scale=2),
        type_=sa.Float(),
        existing_nullable=False,
    )
