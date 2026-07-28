from datetime import datetime, timezone
from typing import Optional
from sqlalchemy.ext.asyncio.session import AsyncSession
from backend.app.transaction.models import Transaction
from backend.app.transaction.enums import (
    TransactionFailureReason,
    TransactionStatusEnum
)
from backend.app.core.logging import get_logger

logger = get_logger()

async def mark_transaction_failed(
        transaction: Transaction,
        reason: TransactionFailureReason,
        details: dict,
        session: AsyncSession,
        error_message: Optional[str] = None,
) -> None:
    try:
        transaction.status = TransactionStatusEnum.Failed

        transaction.failed_reason = reason.value

        current_metada = transaction.transaction_metadata or {}

        failuer_details = {
            "reason": reason.value,
            "timezone": datetime.now(timezone.utc).isoformat(),
            "error_message": error_message,
            **details
        }

        transaction.transaction_metadata = {
            **current_metada,
            "failure_details": failuer_details
        }

        session.add(transaction)
        await session.commit()
        await session.refresh(transaction)

        logger.error(
            f"Transaction {transaction.reference} failed",
            extra={
                "reference": transaction.reference,
                "reason": reason.value,
                "details": failuer_details
            }
        )
    except Exception as e:
        logger.error(f"Error marking transaction as failed: {e}")
        raise 