"""Add someone to our own staff, or change their role.

python -m backend.app.scripts.add_staff ama@example.com support Ama Mensah
"""

import argparse
import asyncio
import secrets

from pydantic import TypeAdapter
from sqlmodel import col, select

from backend.app.auth.models import AccountStatus, StaffRole, User
from backend.app.auth.schema import Email
from backend.app.auth.service import (
    email_password_reset_link,
    end_all_sessions,
    get_user_by_email,
)
from backend.app.auth.utils import hash_password
from backend.app.core.db import async_session, engine
from backend.app.core.logging import get_logger
from backend.app.core.model_registry import load_models
from backend.app.merchants.models import MerchantMember
from backend.app.staff.changes import end_those_of

logger = get_logger()


async def add_staff(
    email: str, role: StaffRole, first_name: str, last_name: str
) -> str:
    load_models()
    email = TypeAdapter(Email).validate_python(email)
    async with async_session() as session:
        user = await get_user_by_email(email, session)
        if user is None:
            user = User(
                email=email,
                first_name=first_name,
                last_name=last_name,
                # Nobody knows this one: they choose their own from the email
                hashed_password=hash_password(secrets.token_hex(32)),
                status=AccountStatus.ACTIVE,
                staff_role=role,
            )
            session.add(user)
            await session.commit()
            email_password_reset_link(user)
            result = f"{email} added as {role.value}. They were emailed a link to set a password"
        else:
            is_merchant = await session.exec(
                select(MerchantMember.id).where(col(MerchantMember.user_id) == user.id)
            )
            if is_merchant.first():
                raise SystemExit(
                    f"{email} belongs to a merchant. Staff need a separate account"
                )
            if user.staff_role is None:
                # They may have signed in without an authenticator app
                await end_all_sessions(user.id, session)
            user.staff_role = role
            await end_those_of(user, session)
            await session.commit()
            result = f"{email} is now {role.value}"
        logger.info(f"Staff role set for user {user.id}: {role.value}")
        return result


async def main(args: argparse.Namespace) -> None:
    try:
        print(await add_staff(args.email, args.role, args.first_name, args.last_name))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    parser.add_argument("role", type=StaffRole, choices=list(StaffRole))
    parser.add_argument("first_name")
    parser.add_argument("last_name")
    asyncio.run(main(parser.parse_args()))
