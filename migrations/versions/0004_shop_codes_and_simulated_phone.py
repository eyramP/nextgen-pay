"""shop codes and the simulated phone

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-29

"""
import secrets
from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0004'
down_revision: Union[str, None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# As in merchants/service.py when this was written
CODE_LETTERS = '23456789abcdefghjkmnpqrstuvwxyz'


def upgrade() -> None:
    op.add_column('merchant', sa.Column('code', sqlmodel.sql.sqltypes.AutoString(length=8), nullable=True))
    db = op.get_bind()
    for (id,) in db.execute(sa.text('select id from merchant')).all():
        code = ''.join(secrets.choice(CODE_LETTERS) for _ in range(8))
        db.execute(sa.text('update merchant set code = :code where id = :id'), {'code': code, 'id': id})
    op.alter_column('merchant', 'code', nullable=False)
    op.create_unique_constraint('merchant_code_key', 'merchant', ['code'])
    op.add_column('payment', sa.Column('visitor', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=True))
    op.add_column('simulatorcharge', sa.Column('by_hand', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column('simulatorcharge', 'by_hand', server_default=None)


def downgrade() -> None:
    op.drop_column('simulatorcharge', 'by_hand')
    op.drop_column('payment', 'visitor')
    op.drop_constraint('merchant_code_key', 'merchant')
    op.drop_column('merchant', 'code')
