"""sessions, hashed security answers and hashed codes

Revision ID: f3a96d18c5b2
Revises: e7b25c9f4a16
"""
from typing import Sequence, Union

from alembic import op
from argon2 import PasswordHasher
import sqlalchemy as sa

revision: str = 'f3a96d18c5b2'
down_revision: Union[str, None] = 'e7b25c9f4a16'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'usersession',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('expires_at', sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_usersession_user_id', 'usersession', ['user_id'])

    # Replace each plain security answer with a hash (same steps as hash_security_answer)
    op.add_column('user', sa.Column('hashed_security_answer', sa.String(255), nullable=True))
    connection = op.get_bind()
    hasher = PasswordHasher()
    rows = connection.execute(sa.text('SELECT id, security_answer FROM "user"')).all()
    for user_id, answer in rows:
        connection.execute(
            sa.text('UPDATE "user" SET hashed_security_answer = :hashed WHERE id = :id'),
            {'hashed': hasher.hash(answer.strip().casefold()), 'id': user_id},
        )
    op.alter_column('user', 'hashed_security_answer', nullable=False)
    op.drop_column('user', 'security_answer')

    # Codes last minutes, so unused ones are dropped rather than converted
    op.drop_column('user', 'otp')
    op.add_column(
        'user', sa.Column('otp_hash', sa.String(64), nullable=False, server_default='')
    )

    # Failed logins no longer lock accounts, so release those locks.
    # Locks set by hand (no failed login) stay.
    op.execute("""
        UPDATE "user"
        SET account_status = 'ACTIVE', failed_login_attempts = 0, last_failed_login = NULL
        WHERE account_status = 'LOCKED' AND last_failed_login IS NOT NULL
    """)


def downgrade() -> None:
    raise RuntimeError(
        "Hashed security answers cannot be turned back into text. Restore a backup instead."
    )
