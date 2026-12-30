from datetime import date, datetime, time, timedelta, timezone
from enum import Enum


class Period(str, Enum):
    TODAY = "today"
    LAST_7_DAYS = "last_7_days"
    LAST_30_DAYS = "last_30_days"
    LAST_90_DAYS = "last_90_days"
    LAST_12_MONTHS = "last_12_months"


# Today is one of them
DAYS = {
    Period.TODAY: 1,
    Period.LAST_7_DAYS: 7,
    Period.LAST_30_DAYS: 30,
    Period.LAST_90_DAYS: 90,
    Period.LAST_12_MONTHS: 365,
}


# From the start up to, but not including, the end
Range = tuple[datetime, datetime]


def _midnight(day: date) -> datetime:
    """Ghana keeps UTC all year, so days and months start at midnight UTC."""
    return datetime.combine(day, time.min, timezone.utc)


def day_range(day: date) -> Range:
    return _midnight(day), _midnight(day + timedelta(days=1))


def month_range(day: date) -> Range:
    """The whole month that this day is in"""
    first = day.replace(day=1)
    # The 1st plus 32 days is always in the next month
    return _midnight(first), _midnight((first + timedelta(days=32)).replace(day=1))


def period_range(period: Period, now: datetime) -> Range:
    _, end = day_range(now.date())
    return end - timedelta(days=DAYS[period]), end


def view_range(period: Period, day: date | None, now: datetime) -> Range:
    """What Home shows: one day if there is one, or else the period"""
    return day_range(day) if day else period_range(period, now)
