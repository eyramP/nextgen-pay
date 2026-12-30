"""deciding about businesses

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

# revision identifiers, used by Alembic.
revision: str = '0027'
down_revision: Union[str, None] = '0026'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("alter type kind add value if not exists 'BUSINESS_CHECKED'")
    op.add_column('papers', sa.Column('decided_at', pg.TIMESTAMP(timezone=True), nullable=True))
    op.add_column('papers', sa.Column('reason', sa.String(length=500), nullable=True))
    # Only when this was undone before, which forgets the reasons
    op.execute("update papers set decided_at = created_at where status <> 'WAITING'")
    op.execute("update papers set reason = 'Unknown' where status = 'REFUSED'")
    op.create_check_constraint('papers_decided_at', 'papers', "(status = 'WAITING') = (decided_at is null)")
    op.create_check_constraint('papers_reason', 'papers', "(status = 'REFUSED') = (reason is not null)")


def downgrade() -> None:
    op.drop_constraint('papers_reason', 'papers')
    op.drop_constraint('papers_decided_at', 'papers')
    op.drop_column('papers', 'reason')
    op.drop_column('papers', 'decided_at')
    # The older version doesn't know these. Postgres can't take a value out of a type
    op.execute("delete from newsitem where event in ('business_approved', 'business_refused')")
