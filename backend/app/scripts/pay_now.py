"""Sends the next payouts at once, with today's money too, for a demo: make payday"""

import asyncio

from backend.app.core.config import settings
from backend.app.core.db import engine
from backend.app.core.model_registry import load_models
from backend.app.core.money import cedis
from backend.app.payouts.payday import pay_now


async def main() -> None:
    if settings.ENVIRONMENT == "production":
        raise SystemExit("This is only for demos, never for production")
    load_models()
    sent = await pay_now()
    for amount in sent:
        print(f"Sent {cedis(amount)} (simulated)")
    if not sent:
        print(
            "Nothing to pay out: no shop has a payout account and at least "
            f"{cedis(settings.SMALLEST_PAYOUT)}"
        )


async def run() -> None:
    try:
        await main()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run())
