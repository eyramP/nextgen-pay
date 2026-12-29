from datetime import date, datetime

from sqlalchemy import BigInteger
from sqlalchemy.dialects import postgresql as pg
from sqlmodel import Column, Field, SQLModel


class MoneyCheck(SQLModel, table=True):
    """What the check of one day found, for one provider"""

    day: date = Field(primary_key=True)
    provider: str = Field(primary_key=True, max_length=20)
    checked_at: datetime = Field(
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False)
    )
    # Pesewas, both without what was under way
    held: int = Field(sa_type=BigInteger)  # by the provider, says the provider
    recorded: int = Field(sa_type=BigInteger)  # in our ledger
