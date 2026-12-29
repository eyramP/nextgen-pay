"""Give an existing user a staff role.

python -m backend.app.scripts.set_role someone@example.com teller
"""
import argparse
import asyncio

from sqlmodel import select

from backend.app.auth.schema import RoleChoicesSchema
from backend.app.core.db import async_session, engine
from backend.app.core.logging import get_logger
from backend.app.core.model_registry import load_models

logger = get_logger()


async def set_role(email: str, role: RoleChoicesSchema) -> None:
    load_models()
    from backend.app.auth.models import User

    async with async_session() as session:
        user = (await session.exec(select(User).where(User.email == email))).first()
        if not user:
            raise SystemExit(f"No user with email {email}")
        old_role = user.role
        user.role = role
        await session.commit()
        logger.info(f"Role changed for user {user.id}: {old_role.value} -> {role.value}")
        print(f"{email}: {old_role.value} -> {role.value}")
    await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("email")
    parser.add_argument("role", type=RoleChoicesSchema, choices=list(RoleChoicesSchema))
    args = parser.parse_args()
    asyncio.run(set_role(args.email, args.role))
