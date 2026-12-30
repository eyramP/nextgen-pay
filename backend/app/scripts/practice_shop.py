"""Fills one practice shop for a demo: make practice

It has six weeks of simulated sales, refunds and payouts, a large payout that waits for
a check, and made-up papers to approve. Run it again to fill the days since, and to get
back what was decided in the last demo. It touches no other shop.

Everything is saved in one commit, so it is never there by half. Only here a payment can
be in the past, which is why this writes the simulator's records itself.
"""

import asyncio
import base64
import random
import secrets
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import Date, cast, func
from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import AccountStatus, User, utc_now
from backend.app.auth.service import get_user_by_email
from backend.app.auth.utils import hash_password
from backend.app.core.background import Lock, only_one
from backend.app.core.config import settings
from backend.app.core.db import async_session, engine
from backend.app.core.model_registry import load_models
from backend.app.core.money import cedis, percentage_fee
from backend.app.ledger import service as ledger
from backend.app.merchants import papers
from backend.app.merchants.models import (
    Merchant,
    MerchantKind,
    MerchantMember,
    MerchantRole,
    Papers,
    PapersStatus,
)
from backend.app.merchants.pausing import let_continue
from backend.app.merchants.schema import NewPapers
from backend.app.merchants.service import get_membership, lock_merchant, new_merchant
from backend.app.payments import service as payments
from backend.app.payments.models import (
    Channel,
    FailureReason,
    Payment,
    PaymentStatus,
    Refund,
    RefundStatus,
)
from backend.app.payments.periods import day_range
from backend.app.payments.simulator import SIMULATOR, SimulatorCharge, SimulatorRefund
from backend.app.payouts import payday
from backend.app.payouts.models import Payout, PayoutAccount, PayoutStatus
from backend.app.payouts.service import get_accounts
from backend.app.payouts.simulator import SimulatedPayouts, SimulatorPayout
from backend.app.payouts.workdays import first_workday, holidays_since, workday
from backend.app.staff.activity import record
from backend.app.staff.models import Event

NAME = "Practice shop (simulated)"
# Nobody can get email at example.com, so nobody else can own this address
EMAIL = "practice-shop@example.com"
# Always the same, so a real shop with this name is never taken for it
SHOP_ID = uuid.uuid5(uuid.NAMESPACE_URL, "nextgen-pay/practice-shop")
OWNER_ID = uuid.uuid5(uuid.NAMESPACE_URL, "nextgen-pay/practice-shop/owner")
REGISTRATION_NUMBER = "CS000000000"
TIN = "C0000000000"

DAYS = 42
# Our list of holidays may not go back this far
CHRISTMAS = {(12, 25), (12, 26)}
# Pesewas. Above those of a new shop, so that it could take the large order
LIMITS = {"payment_limit": 5_000_00, "daily_limit": 50_000_00}
ACCOUNT = ("mtn", "233240000000")
GOODS = [
    "Kente cloth",
    "Shea butter",
    "Woven basket",
    "Glass beads",
    "Batik shirt",
    "Leather sandals",
    "Carved stool",
]
# All of them with 000 after it, so they are easy to know as made up
WALLETS = {
    Channel.MTN: "23324000",
    Channel.TELECEL: "23320000",
    Channel.AT: "23327000",
}
CARDS = [("visa", "4242"), ("mastercard", "4444")]
# The large order, in percent of the amount above which a payout has to be checked.
# More than 100, because our fee goes off
ORDER = [24, 23, 22, 20, 19, 17]


@dataclass
class Filled:
    sales: int  # how many
    waiting: Payout | None


async def fill() -> Filled:
    now = utc_now()
    # The daily check would see half of it as a difference. This also stops a second one
    async with only_one(Lock.CHECK_MONEY) as free, async_session() as session:
        if not free:
            raise SystemExit("Busy right now, so please try again in a moment")
        shop = await _shop(now, session)
        sales = await _fill_days(shop, now, session)
        waiting = await _large_payout(shop, now, session)
        record(
            None,
            Event.PRACTICE_SHOP_FILLED,
            session,
            merchant_id=shop.id,
            detail=f"{sales} simulated payments",
        )
        if not await _send_papers(shop, session):
            await session.commit()
    return Filled(sales, waiting)


async def _shop(now: datetime, session: AsyncSession) -> Merchant:
    """As it was before a demo, or a new one"""
    if await session.get(Merchant, SHOP_ID) is None:
        return await _open(now, session)
    shop = await lock_merchant(SHOP_ID, session)
    let_continue(shop)
    # Then its papers can be approved again. The log keeps what was decided
    await session.exec(
        delete(Papers).where(
            col(Papers.merchant_id) == shop.id,
            col(Papers.status) == PapersStatus.APPROVED,
        )
    )
    shop.kind = MerchantKind.INDIVIDUAL
    shop.payment_limit, shop.daily_limit = LIMITS.values()
    account, _ = await get_accounts(shop.id, session)
    if account:
        account.stopped_at = None
    return shop


async def _open(now: datetime, session: AsyncSession) -> Merchant:
    if await get_user_by_email(EMAIL, session):
        raise SystemExit(f"Someone already signed up as {EMAIL}, so nothing was made")
    start, _ = day_range(now.date() - timedelta(days=DAYS))
    owner = User(
        id=OWNER_ID,
        email=EMAIL,
        first_name="Practice",
        last_name="Owner",
        # Nobody knows it. A new one can be asked for on the sign-in page
        hashed_password=hash_password(secrets.token_urlsafe(32)),
        status=AccountStatus.ACTIVE,
        created_at=start,
    )
    shop = new_merchant(NAME)
    shop.id = SHOP_ID
    shop.created_at = start
    shop.payment_limit, shop.daily_limit = LIMITS.values()
    session.add_all([owner, shop])
    await session.flush()
    institution, number = ACCOUNT
    session.add_all(
        [
            MerchantMember(
                user_id=owner.id,
                merchant_id=shop.id,
                role=MerchantRole.OWNER,
                created_at=start,
            ),
            PayoutAccount(
                merchant_id=shop.id,
                created_by=owner.id,
                institution=institution,
                number=number,
                holder_name=await SimulatedPayouts().holder(institution, number),
                provider=SIMULATOR,
                created_at=start,
                confirmed_at=start,
            ),
        ]
    )
    await session.flush()
    return shop


async def _fill_days(shop: Merchant, now: datetime, session: AsyncSession) -> int:
    """Each earlier day without payments, in order, with the payout of that morning"""
    today = now.date()
    first = today - timedelta(days=DAYS)
    day_of = cast(func.timezone("UTC", col(Payment.created_at)), Date)
    busy = set(
        await session.exec(
            select(day_of).where(Payment.merchant_id == shop.id).distinct()
        )
    )
    holidays = await holidays_since(first, session)
    sales = 0
    for day in (first + timedelta(days=n) for n in range(DAYS)):
        if day in busy:
            continue
        if workday(day, holidays) == day and (day.month, day.day) not in CHRISTMAS:
            await _pay_out(shop, day, session)
        sales += await _sell(shop, day, session)
    return sales


async def _sell(shop: Merchant, day: date, session: AsyncSession) -> int:
    """An ordinary day. The same day always has the same sales"""
    dice = random.Random(day.toordinal())  # noqa: S311
    opens = day_range(day)[0] + timedelta(hours=8)
    minutes = sorted(dice.sample(range(10 * 60), dice.randint(4, 9)))
    for minute in minutes:
        at = opens + timedelta(minutes=minute, seconds=dice.randrange(60))
        failure = dice.choice(
            [FailureReason.DECLINED, FailureReason.INSUFFICIENT_FUNDS]
        )
        payment = await _payment(
            shop,
            dice.randint(20, 400) * 1_00,
            at,
            dice,
            session,
            failure if dice.random() < 0.1 else None,
        )
        if payment.status == PaymentStatus.PAID and dice.random() < 0.05:
            await _refund(payment, at + timedelta(minutes=20), session)
    return len(minutes)


async def _payment(
    shop: Merchant,
    amount: int,
    at: datetime,
    dice: random.Random,
    session: AsyncSession,
    failure: FailureReason | None = None,
) -> Payment:
    channel = dice.choice([*WALLETS, Channel.MTN, Channel.CARD])
    phone = brand = last4 = None
    if channel == Channel.CARD:
        brand, last4 = dice.choice(CARDS)
    else:
        phone = f"{WALLETS[channel]}{dice.randrange(10**4):04}"
    done = at + timedelta(seconds=dice.randint(5, 50))
    payment = Payment(
        merchant_id=shop.id,
        idempotency_key=str(uuid.uuid4()),
        amount=amount,
        fee=percentage_fee(amount, shop.fee_bps),
        channel=channel,
        customer_phone=phone,
        card_brand=brand,
        card_last4=last4,
        description=dice.choice(GOODS),
        provider=SIMULATOR,
        created_at=at,
        next_check_at=at,
    )
    session.add_all(
        [
            payment,
            SimulatorCharge(
                reference=payment.id,
                amount=amount,
                failure=failure,
                answered_at=done,
                card=channel == Channel.CARD,
                card_brand=brand,
                card_last4=last4,
            ),
        ]
    )
    if failure:
        payment.status = PaymentStatus.FAILED
        payment.failure_reason = failure
        payment.completed_at = done
    else:
        await payments.save_paid(payment, done, session)
    return payment


async def _refund(payment: Payment, at: datetime, session: AsyncSession) -> None:
    """Half of it, on the same day, so the shop's balance always has it"""
    done = at + timedelta(seconds=4)
    refund = Refund(
        merchant_id=payment.merchant_id,
        payment_id=payment.id,
        made_by=OWNER_ID,
        idempotency_key=str(uuid.uuid4()),
        amount=payment.amount // 2,
        status=RefundStatus.REFUNDED,
        provider=SIMULATOR,
        created_at=at,
        completed_at=done,
        next_check_at=at,
    )
    payment.refunded = refund.amount
    session.add_all(
        [
            refund,
            SimulatorRefund(
                reference=refund.id,
                charge=payment.id,
                amount=refund.amount,
                answered_at=done,
            ),
        ]
    )
    shop = ledger.merchant_account(payment.merchant_id)
    await ledger.record(
        f"refund:{refund.id}",
        {shop: refund.amount, ledger.IN_TRANSIT: -refund.amount},
        session,
    )
    await _arrived(f"refund:{refund.id}:refunded", refund.amount, session)


async def _pay_out(shop: Merchant, day: date, session: AsyncSession) -> None:
    """What the morning of this day would have done"""
    at = payday.payout_time(day)
    payout = await _take_out(shop, day, day_range(day)[0], at, at, session)
    if payout is None or payout.status == PayoutStatus.WAITING:
        return
    payout.status = PayoutStatus.PAID
    payout.completed_at = at + timedelta(seconds=4)
    session.add(
        SimulatorPayout(
            reference=payout.id, amount=payout.amount, answered_at=payout.completed_at
        )
    )
    await _arrived(f"payout:{payout.id}:paid", payout.amount, session)


async def _take_out(
    shop: Merchant,
    day: date | None,
    until: datetime,
    due: datetime,
    at: datetime,
    session: AsyncSession,
) -> Payout | None:
    """Not when it is too little. A real run then saves nothing, but here the sales of
    other days are in the same commit"""
    balance, for_later = (
        await session.exec(
            select(
                ledger.balance_of(shop.id),
                payments.not_for_payout(shop.id, due, since=until),
            )
        )
    ).one()
    if balance - for_later < settings.SMALLEST_PAYOUT:
        return None
    started = await payday.take_out(shop.id, day, until, due, session, at)
    return started[0] if started else None


async def _arrived(key: str, amount: int, session: AsyncSession) -> None:
    provider = ledger.provider_account(SIMULATOR)
    await ledger.record(key, {ledger.IN_TRANSIT: amount, provider: -amount}, session)


async def _large_payout(
    shop: Merchant, now: datetime, session: AsyncSession
) -> Payout | None:
    """The one that waits, or a new one from a large order"""
    found = await session.exec(
        select(Payout)
        .where(Payout.merchant_id == shop.id, Payout.status == PayoutStatus.WAITING)
        .limit(1)
    )
    if waiting := found.first():
        return waiting
    # After a refusal the money of the last order is still there
    limit = settings.CHECK_PAYOUTS_ABOVE
    if await ledger.merchant_balance(shop.id, session) <= limit * 11 // 10:
        dice = random.Random(now.timestamp())  # noqa: S311
        for minute, percent in enumerate(ORDER):
            at = now - timedelta(minutes=10 - minute)
            await _payment(shop, limit * percent // 100, at, dice, session)
    due = payday.payout_time(
        await first_workday(now.date() + timedelta(days=1), session)
    )
    return await _take_out(shop, None, now, due, now, session)


async def _send_papers(shop: Merchant, session: AsyncSession) -> bool:
    """Commits everything, unless papers wait already"""
    before = await papers.latest(shop.id, session)
    if before and before.status == PapersStatus.WAITING:
        return False
    owner = await get_membership(OWNER_ID, shop.id, session)
    if owner is None:
        raise SystemExit("The practice shop has lost its owner, so nothing was changed")
    data = NewPapers(
        registration_number=REGISTRATION_NUMBER,
        tin=TIN,
        certificate=base64.b64encode(_certificate()),
    )
    await papers.send(owner, data, str(uuid.uuid4()), session)
    return True


def _certificate() -> bytes:
    """A page that nobody can take for a real one"""
    lines = [
        ("Practice certificate", 28),
        ("Made up for a demo. This is not a real document.", 14),
        (f"Business: {NAME}".replace("(", r"\(").replace(")", r"\)"), 14),
        (f"Registration number: {REGISTRATION_NUMBER}", 14),
        (f"TIN: {TIN}", 14),
    ]
    text = "BT 60 740 Td 32 TL " + " ".join(
        f"/F1 {size} Tf ({line}) Tj T*" for line, size in lines
    )
    parts = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 5 0 R"
        " /Resources << /Font << /F1 4 0 R >> >> >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(text) + 3} >>\nstream\n{text} ET\nendstream",
    ]
    file, starts = "%PDF-1.4\n", []
    for number, part in enumerate(parts, 1):
        starts.append(len(file))
        file += f"{number} 0 obj\n{part}\nendobj\n"
    table = "".join(f"{start:010} 00000 n \n" for start in starts)
    size = len(parts) + 1
    file += (
        f"xref\n0 {size}\n0000000000 65535 f \n{table}"
        f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{len(file)}\n%%EOF\n"
    )
    return file.encode("ascii")


async def main() -> None:
    if settings.ENVIRONMENT == "production":
        raise SystemExit("This is only for demos, never for production")
    if not settings.ENCRYPTION_KEY:
        raise SystemExit("Add ENCRYPTION_KEY first. See docs/staff.md")
    load_models()
    filled = await fill()
    print(f"{NAME}: {filled.sales} earlier sales added")
    if filled.waiting:
        print(f"A payout of {cedis(filled.waiting.amount)} waits for finance")
    else:
        print("No payout could start. Look at its payout account on the shop's page")
    print("Its papers wait for compliance. Open To do under /staff")


async def run() -> None:
    try:
        await main()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run())
