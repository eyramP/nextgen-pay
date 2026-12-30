"""Let someone on our staff set up their authenticator app again, when no admin can.

python -m backend.app.scripts.reset_authenticator ama@example.com
"""

import argparse
import asyncio

from pydantic import TypeAdapter
from sqlmodel import select

from backend.app.auth.models import User
from backend.app.auth.schema import Email
from backend.app.core.db import async_session, engine
from backend.app.core.model_registry import load_models
from backend.app.staff import people, service


async def reset_authenticator(email: str) -> str:
    load_models()
    email = TypeAdapter(Email).validate_python(email)
    async with async_session() as session:
        result = await session.exec(
            select(User).where(User.email == email).with_for_update()
        )
        user = result.first()
        if user is None or user.staff_role is None:
            raise SystemExit(f"{email} is not on our staff")
        if not await service.has_authenticator(user.id, session):
            raise SystemExit(f"{email} has no authenticator app yet")
        await people.reset_authenticator(user, None, session)
    return f"{email} was signed out and emailed. They set up the app when they sign in"


async def main(args: argparse.Namespace) -> None:
    try:
        print(await reset_authenticator(args.email))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    asyncio.run(main(parser.parse_args()))
