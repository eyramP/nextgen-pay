"""The public holidays on which no payouts go out.

make holidays
make holidays args="add 2027-03-10 Shaqq Day"
make holidays args="remove 2027-03-10"
"""

import argparse
import asyncio
from datetime import date

from sqlmodel import col, select

from backend.app.core.db import async_session, engine
from backend.app.core.model_registry import load_models
from backend.app.payouts.models import Holiday


async def show() -> None:
    async with async_session() as session:
        for holiday in await session.exec(select(Holiday).order_by(col(Holiday.day))):
            print(f"{holiday.day:%a %d %b %Y}  {holiday.name}")


async def add(day: date, name: str) -> None:
    """Or give it another name"""
    async with async_session() as session:
        await session.merge(Holiday(day=day, name=name))
        await session.commit()


async def remove(day: date) -> None:
    async with async_session() as session:
        holiday = await session.get(Holiday, day)
        if holiday is None:
            raise SystemExit(f"{day} is not in the list")
        await session.delete(holiday)
        await session.commit()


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
