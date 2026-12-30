"""The public holidays on which no payouts go out.

make holidays
make holidays args="add 2027-03-10 Shaqq Day"
make holidays args="remove 2027-03-10"

Only days from tomorrow on can change. Staff can do the same under Money.
"""

import argparse
import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date

from fastapi import HTTPException
from pydantic import ValidationError
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.core.db import async_session, engine
from backend.app.core.model_registry import load_models
from backend.app.payouts.models import Holiday
from backend.app.staff import holidays
from backend.app.staff.schema import HolidayName


async def show() -> None:
    async with async_session() as session:
        for holiday in await session.exec(select(Holiday).order_by(col(Holiday.day))):
            print(f"{holiday.day:%a %d %b %Y}  {holiday.name}")


async def add(day: date, name: str) -> None:
    """Or give it another name"""
    try:
        name = HolidayName(name=name).name
    except ValidationError:
        raise SystemExit("A name has 2 to 100 characters") from None
    async with _change() as session:
        if await session.get(Holiday, day):
            await holidays.rename(None, day, name, session)
        else:
            await holidays.add(None, day, name, session)


async def remove(day: date) -> None:
    async with _change() as session:
        await holidays.remove(None, day, session)


@asynccontextmanager
async def _change() -> AsyncIterator[AsyncSession]:
    async with async_session() as session:
        try:
            yield session
        except HTTPException as e:
            raise SystemExit(e.detail["message"]) from None


async def main(args: argparse.Namespace) -> None:
    load_models()
    try:
        if args.action == "add":
            await add(args.day, " ".join(args.name))
        elif args.action == "remove":
            await remove(args.day)
        await show()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    actions = parser.add_subparsers(dest="action")
    adding = actions.add_parser("add")
    adding.add_argument("day", type=date.fromisoformat)
    adding.add_argument("name", nargs="+")
    removing = actions.add_parser("remove")
    removing.add_argument("day", type=date.fromisoformat)
    asyncio.run(main(parser.parse_args()))
