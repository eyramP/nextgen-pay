"""notifications

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-29

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0016'
down_revision: Union[str, None] = '0015'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'device',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('installation_id', sa.String(length=255), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('session_id', sa.Uuid(), nullable=False),
        sa.Column('seen_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['session_id'], ['usersession.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('installation_id'),
    )
    op.create_index('ix_device_session_id', 'device', ['session_id'])
    op.create_index('ix_device_user_id', 'device', ['user_id'])
    op.create_table(
        'switchedoff',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('merchant_id', sa.Uuid(), nullable=False),
        sa.Column('kind', sa.Enum('PAYMENT_RECEIVED', 'PAYOUT_SENT', 'PAYOUT_PROBLEM', 'ACCOUNT_CHANGED', 'REFUND_FAILED', name='kind'), nullable=False),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchant.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id', 'merchant_id', 'kind'),
    )


def downgrade() -> None:
    op.drop_table('switchedoff')
    op.drop_table('device')
    op.execute('drop type kind')
