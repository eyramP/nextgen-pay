"""multiple accounts per user and salutation enum name

Revision ID: e7b25c9f4a16
Revises: c4e1a7d20b35
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'e7b25c9f4a16'
down_revision: Union[str, None] = 'c4e1a7d20b35'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # The profile migration created "salutationsenum", but the model uses "salutationenum".
    # Databases already corrected by hand are left working.
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'salutationsenum') THEN
                IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'salutationenum') THEN
                    ALTER TABLE profile ALTER COLUMN title
                        TYPE salutationenum USING title::text::salutationenum;
                    DROP TYPE salutationsenum;
                ELSE
                    ALTER TYPE salutationsenum RENAME TO salutationenum;
                END IF;
            END IF;
        END $$;
    """)
    op.execute("ALTER TABLE bankaccount DROP CONSTRAINT IF EXISTS bankaccount_user_id_key")
    op.create_index('ix_bankaccount_user_id', 'bankaccount', ['user_id'])


def downgrade() -> None:
    # Fails if any user already has more than one account
    op.drop_index('ix_bankaccount_user_id', table_name='bankaccount')
    op.create_unique_constraint('bankaccount_user_id_key', 'bankaccount', ['user_id'])
    op.execute("ALTER TYPE salutationenum RENAME TO salutationsenum")
