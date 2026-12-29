from uuid import UUID
import uuid
from decimal import Decimal
from datetime import timedelta, timezone, datetime
from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.core.logging import get_logger
from backend.app.bank_account.models import BankAccount
from backend.app.transaction.models import IdempotencyKey, Transaction
from backend.app.bank_account.enums import AccountStatusEnum
from backend.app.transaction.enums import TransactionStatusEnum, TransactionCategoryEnum, TransactionTypeEnum
from backend.app.transaction.models import Transaction
from backend.app.auth.utils import generate_otp, hash_otp, verify_security_answer
from backend.app.bank_account.utils import calculate_conversion
from backend.app.transaction.utils import mark_transaction_failed
from backend.app.core.config import settings

from backend.app.auth.models import User

logger = get_logger()

DEPOSIT_ENDPOINT = "bank-account/deposit"


def deposit_error(status_code: int, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"status": "error", "message": message},
    )


async def find_previous_deposit(
        *,
        teller_id: UUID,
        idempotency_key: str,
        session: AsyncSession
    ) -> Transaction | None:
    result = await session.exec(
        select(IdempotencyKey).where(
            IdempotencyKey.user_id == teller_id,
            IdempotencyKey.endpoint == DEPOSIT_ENDPOINT,
            IdempotencyKey.key == idempotency_key,
        )
    )
    saved = result.first()
    if not saved:
        return None
    return await session.get(Transaction, UUID(saved.response_body["transaction_id"]))


async def process_deposit(
        # * means all arguments passed must be keyword arguments
        *,
        amount: Decimal,
        account_id: UUID,
        teller_id: UUID,
        description: str,
        idempotency_key: str,
        session: AsyncSession
    ) -> tuple[Transaction, BankAccount, User, bool]:
    """The last value returned is True when this is a retry of a deposit already made."""
    try:
        # Lock the account row, so deposits to the same account run one at a time
        statement = (
            select(BankAccount, User)
            .join(User)
            .where(BankAccount.id == account_id)
            .with_for_update(of=BankAccount)
        )

        result = await session.exec(statement)
        account_user = result.first()

        if not account_user:
            raise deposit_error(status.HTTP_404_NOT_FOUND, "Account not found")

        account, account_owner = account_user

        # Check for a retry only after the lock, so a retry sent at the same moment waits here
        previous = await find_previous_deposit(
            teller_id=teller_id, idempotency_key=idempotency_key, session=session
        )
        if previous:
            if (
                previous.receiver_account_id != account_id
                or previous.amount != amount
                or previous.description != description
            ):
                raise deposit_error(
                    status.HTTP_422_UNPROCESSABLE_ENTITY,
                    "This Idempotency-Key was already used for a different deposit",
                )
            await session.rollback()
            await session.refresh(previous)
            await session.refresh(account)
            await session.refresh(account_owner)
            return previous, account, account_owner, True

        if account.user_id == teller_id:
            raise deposit_error(
                status.HTTP_403_FORBIDDEN, "Tellers cannot deposit into their own account"
            )

        if amount > settings.MAX_TELLER_DEPOSIT:
            raise deposit_error(
                status.HTTP_403_FORBIDDEN, "Amount is above the teller deposit limit"
            )

        if account.account_status != AccountStatusEnum.Active:
            raise deposit_error(status.HTTP_400_BAD_REQUEST, "Account is not active")

        teller = await session.get(User, teller_id)
        balance_before = account.balance
        balance_after = balance_before + amount

        transaction = Transaction(
            amount=amount,
            description=description,
            reference=f"DEP{uuid.uuid4().hex.upper()}",
            transaction_type=TransactionTypeEnum.Deposit,
            transaction_category=TransactionCategoryEnum.Credit,
            status=TransactionStatusEnum.Completed,
            completed_at=datetime.now(timezone.utc),
            balance_before=balance_before,
            balance_after=balance_after,
            receiver_account_id=account_id,
            receiver_id=account_owner.id,
            processed_by=teller_id,
            transaction_metadata={
                "currency": account.currency,
                "account_number": account.account_number,
                "teller_name": teller.full_name if teller else None,
                "teller_email": teller.email if teller else None,
            }
        )
        account.balance = balance_after

        # Saved in the same commit as the money, so both happen or neither does
        session.add(transaction)
        session.add(account)
        session.add(
            IdempotencyKey(
                key=idempotency_key,
                user_id=teller_id,
                endpoint=DEPOSIT_ENDPOINT,
                response_code=status.HTTP_201_CREATED,
                response_body={"transaction_id": str(transaction.id)},
                expires_at=datetime.now(timezone.utc) + timedelta(days=1),
            )
        )
        await session.commit()

        await session.refresh(transaction)
        await session.refresh(account)

        return transaction, account, account_owner, False
    except HTTPException:
        await session.rollback()
        raise
    except IntegrityError as e:
        await session.rollback()
        logger.error(f"Deposit conflict: {type(e.orig).__name__}")
        raise deposit_error(
            status.HTTP_409_CONFLICT,
            "This deposit conflicts with another request. Retry with the same Idempotency-Key",
        )
    except Exception as e:
        await session.rollback()
        logger.error(f"Failed to process deposit: {e}")
        raise deposit_error(
            status.HTTP_500_INTERNAL_SERVER_ERROR, "failed to process deposit"
        )

async def initiate_transfer(
        *,
        sender_id: uuid.UUID,
        sender_account_id: uuid.UUID,
        receiver_account_number: str,
        amount: Decimal,
        description: str,
        security_answer: str,
        session:AsyncSession
) -> tuple[Transaction, BankAccount, BankAccount, User, User, str]:
    """Function to initiate bank transfer
       Returns, Transaction, sender bank account,
       receiver bank account, sender object, receiver object
       and the OTP to email, which is only stored as a hash
    """
    try:
        receiver_account_result = await session.exec(
            select(BankAccount).where(
              BankAccount.account_number == receiver_account_number,
              BankAccount.user_id == sender_id
            )
        )

        receiver_account = receiver_account_result.first()

        if receiver_account:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "status": "error",
                    "message": "Cannot transfer to your own account",
                    "action": "Please use a different recipient account"
                }
            )

        sender_stmt = (
            select(BankAccount, User)
            .join(User)
            .where(
                BankAccount.id == sender_account_id,
                BankAccount.user_id == sender_id
            )
        )

        sender_result = await session.exec(sender_stmt)
        sender_data = sender_result.first()

        if not sender_data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "status": "error",
                    "message": "Sender account not found"
                }
            )

        sender_account, sender = sender_data

        if sender_account.account_status != AccountStatusEnum.Active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "status": "error",
                    "message": "Sender account is not active"
                }
            )

        if not verify_security_answer(security_answer, sender.hashed_security_answer):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={
                    "status": "error",
                    "message": "Incorrect security answer"
                }
            )

        receiver_stmt = (
            select(BankAccount, User)
            .join(User)
            .where(BankAccount.account_number == receiver_account_number)
        )
        receiver_result = await session.exec(receiver_stmt)
        receiver_data = receiver_result.first()

        if not receiver_data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "status": "error",
                    "message": "Receiver account not found",
                }
            )

        receiver_account, receiver = receiver_data

        if receiver_account.account_status != AccountStatusEnum.Active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "status": "error",
                    "message": "Receiver account is not active",
                }
            )

        if sender_account.balance < amount:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "status": "error",
                    "message": "Insufficient funds"
                }
            )

        try:
            if sender_account.currency != receiver_account.currency:
                converted_amount, exchange_rate, conversion_fee = calculate_conversion(
                    amount,
                    sender_account.currency,
                    receiver_account.currency
                )
            else:
                converted_amount = amount
                exchange_rate = Decimal("1.0")
                conversion_fee = Decimal("0")

        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "status": "error",
                    "message": f"Currency conversion failed: {str(e)}"
                }
            )

        reference = f"TRF{uuid.uuid4().hex.upper()}"

        transaction = Transaction(
            amount=amount,
            description=description,
            reference=reference,
            transaction_type=TransactionTypeEnum.Transfer,
            transaction_category=TransactionCategoryEnum.Debit,
            status=TransactionStatusEnum.Pending,
            balance_before=sender_account.balance,
            balance_after=sender_account.balance - amount,
            sender_account_id=sender_account.id,
            receiver_account_id=receiver_account.id,
            sender_id=sender.id,
            receiver_id=receiver.id,
            transaction_metadata={
                "conversion_rate": str(exchange_rate),
                "conversion_fee": str(conversion_fee),
                "original_amount": str(amount),
                "converted_amount": str(converted_amount),
                "from_currency": sender_account.currency.value,
                "to_currency": receiver_account.currency.value,
            }
        )

        otp = generate_otp()

        sender.otp_hash = hash_otp(otp, sender.id, "transfer")
        sender.otp_expiry_time = datetime.now(timezone.utc) + timedelta(minutes=settings.OTP_EXPIRATION_MINUTES)

        session.add(transaction)
        session.add(sender)
        await session.commit()
        await session.refresh(transaction)

        return transaction, sender_account, receiver_account, sender, receiver, otp

    except HTTPException:
        await session.rollback()
        raise
    except Exception as e:
        await session.rollback()
        logger.error(f"Failed to initiate transfer: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "status": "error",
                "message": "Failed to initiate transfer"
            }
        )