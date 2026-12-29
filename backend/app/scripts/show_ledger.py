"""Shows the ledger's totals, whether they balance, and whether providers hold as much.

Run with: make ledger
"""

import asyncio
import sys

from backend.app.core.db import async_session
from backend.app.core.model_registry import load_models
from backend.app.core.money import cedis
from backend.app.ledger.models import AccountKind
from backend.app.ledger.service import totals
from backend.app.moneycheck import service as moneycheck

LABELS = {
    AccountKind.PROVIDER: ("Held by providers", 1),
    AccountKind.MERCHANT: ("Owed to merchants", -1),
    AccountKind.IN_TRANSIT: ("On its way out", -1),
    AccountKind.FEES: ("Our fees", -1),
}


async def show_ledger() -> bool:
    load_models()
    async with async_session() as session:
        sums = await totals(session)
    for kind, (label, sign) in LABELS.items():
        print(f"{label:<20}{cedis(sign * sums.get(kind, 0)):>20}")
    balanced = sum(sums.values()) == 0
    print("The ledger balances" if balanced else "THE LEDGER DOES NOT BALANCE")
    return await _check_providers() and balanced


async def _check_providers() -> bool:
    agreed = True
    for name in await moneycheck.providers():
        found = await moneycheck.compare(name)
        if found is None:
            print(f"{name} did not answer, so we don't know what it holds")
            agreed = False
            continue
        text = str(found)
        if found.difference:
            text = f"DIFFERENCE: {text}"
            agreed = False
        if found.under_way:
            text += f". Left out: {found.under_way} under way"
        if found.late:
            text += f", {found.late} of them for more than a day"
        print(text)
    return agreed


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(show_ledger()) else 1)
