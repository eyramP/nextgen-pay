"""Add someone to our own staff, or change their role.

python -m backend.app.scripts.add_staff ama@example.com support Ama Mensah

In production only for the first two admins. After that, admins do it under Our staff,
where a second one has to approve it.
"""

import argparse
import asyncio

from fastapi import HTTPException
from pydantic import TypeAdapter

from backend.app.auth.models import StaffRole
from backend.app.auth.schema import Email
from backend.app.auth.service import email_welcome_link, get_user_by_email
from backend.app.core.config import settings
from backend.app.core.db import async_session, engine
from backend.app.core.logging import get_logger
from backend.app.core.model_registry import load_models
from backend.app.staff import roles
from backend.app.staff.activity import record
from backend.app.staff.changes import end_those_of
from backend.app.staff.models import Event

logger = get_logger()


async def add_staff(
    email: str, role: StaffRole, first_name: str, last_name: str
) -> str:
    load_models()
    email = TypeAdapter(Email).validate_python(email)
    async with async_session() as session:
        await roles.lock_roles(session)
        if (
            settings.ENVIRONMENT == "production"
            and await roles.count_admins(session) >= roles.FEWEST_ADMINS
        ):
            raise SystemExit("There are two admins, so they do this under Our staff")
        user = await get_user_by_email(email, session, lock=True)
        if user and user.staff_role:
            detail = f"Role {user.staff_role.value} to {role.value}"
            user.staff_role = role
            await end_those_of(user, session)
            event = Event.ROLE_CHANGED
            result = f"{email} is now {role.value}"
        else:
            try:
                user = await roles.add_colleague(
                    email, first_name, last_name, role, session
                )
            except HTTPException as e:
                raise SystemExit(f"{e.detail['message']}. {e.detail['action']}")
            detail = f"As {role.value}"
            event = Event.STAFF_ADDED
            result = f"{email} added as {role.value}. They were emailed a link to set a password"
        record(None, event, session, about_user_id=user.id, detail=detail)
        await session.commit()
        if event == Event.STAFF_ADDED:
            email_welcome_link(user)
        logger.info(f"Staff role set for user {user.id}: {role.value}")
        return result


async def main(args: argparse.Namespace) -> None:
    try:
        print(await add_staff(args.email, args.role, args.first_name, args.last_name))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("email")
    parser.add_argument("role", type=StaffRole, choices=list(StaffRole))
    parser.add_argument("first_name")
    parser.add_argument("last_name")
    asyncio.run(main(parser.parse_args()))
