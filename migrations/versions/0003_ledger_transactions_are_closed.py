"""ledger transactions are closed once committed

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-29

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0003'
down_revision: Union[str, None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# xmin is the database transaction that wrote the row. Inside a savepoint it differs,
# so this refuses there too
CLOSED = """
create function ledger_transaction_is_closed() returns trigger language plpgsql as $$
begin
    if not exists (
        select from ledgertransaction
        where id = new.transaction_id
        and xmin::text = (pg_current_xact_id()::text::bigint % 4294967296)::text
    ) then
        raise exception 'Ledger transaction % is closed. Record a new one instead',
            new.transaction_id;
    end if;
    return new;
end $$
"""


def upgrade() -> None:
    op.execute(CLOSED)
    op.execute(
        'create trigger transaction_is_closed before insert on ledgerentry '
        'for each row execute function ledger_transaction_is_closed()'
    )


def downgrade() -> None:
    op.execute('drop trigger transaction_is_closed on ledgerentry')
    op.execute('drop function ledger_transaction_is_closed')
