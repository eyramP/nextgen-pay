from datetime import datetime, timedelta
from enum import Enum


class Period(str, Enum):
    TODAY = "today"
    LAST_7_DAYS = "last_7_days"  # today and the six days before
    THIS_MONTH = "this_month"
    LAST_MONTH = "last_month"


def period_range(period: Period, now: datetime) -> tuple[datetime, datetime]:
    """From the start up to, but not including, the end.

    Ghana keeps UTC all year, so days and months start at midnight UTC.
    """
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today + timedelta(days=1)
    this_month = today.replace(day=1)
    if period == Period.TODAY:
        return today, tomorrow
    if period == Period.LAST_7_DAYS:
        return today - timedelta(days=6), tomorrow
    if period == Period.THIS_MONTH:
        # The 1st plus 32 days is always in the next month
        return this_month, (this_month + timedelta(days=32)).replace(day=1)
    return (this_month - timedelta(days=1)).replace(day=1), this_month
