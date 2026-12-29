"""Shows the ledger's totals and whether they balance. Run with: make ledger"""

import asyncio
import sys

from backend.app.core.db import async_session
from backend.app.core.model_registry import load_models
from backend.app.core.money import cedis
from backend.app.ledger.models import AccountKind
from backend.app.ledger.service import totals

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
    return balanced


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(show_ledger()) else 1)
