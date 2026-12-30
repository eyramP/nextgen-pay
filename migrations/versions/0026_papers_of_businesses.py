"""papers of businesses

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

# revision identifiers, used by Alembic.
revision: str = '0026'
down_revision: Union[str, None] = '0025'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('papers',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('merchant_id', sa.Uuid(), nullable=False),
    sa.Column('sent_by', sa.Uuid(), nullable=False),
    sa.Column('idempotency_key', sa.String(length=100), nullable=False),
    sa.Column('status', sa.Enum('WAITING', 'APPROVED', 'REFUSED', name='papersstatus'), nullable=False),
    sa.Column('registration_number', sa.Text(), nullable=False),
    sa.Column('tin', sa.Text(), nullable=False),
    sa.Column('file_kind', sa.Enum('JPG', 'PNG', 'PDF', name='filekind'), nullable=False),
    sa.Column('created_at', pg.TIMESTAMP(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['merchant_id'], ['merchant.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['sent_by'], ['user.id']),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('merchant_id', 'idempotency_key')
    )
    op.create_index('papers_one_waiting', 'papers', ['merchant_id'], unique=True, postgresql_where=sa.text("status = 'WAITING'"))
    op.create_table('papersfile',
    sa.Column('papers_id', sa.Uuid(), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['papers_id'], ['papers.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('papers_id')
    )


def downgrade() -> None:
    op.drop_table('papersfile')
    op.drop_table('papers')
    op.execute('drop type papersstatus')
    op.execute('drop type filekind')
