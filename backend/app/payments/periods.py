from datetime import date, datetime, time, timedelta, timezone
from enum import Enum


class Period(str, Enum):
    TODAY = "today"
    LAST_7_DAYS = "last_7_days"  # today and the six days before
    THIS_MONTH = "this_month"
    LAST_MONTH = "last_month"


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
    today = now.date()
    if period == Period.TODAY:
        return day_range(today)
    if period == Period.LAST_7_DAYS:
        return _midnight(today - timedelta(days=6)), day_range(today)[1]
    if period == Period.THIS_MONTH:
        return month_range(today)
    return month_range(today.replace(day=1) - timedelta(days=1))


def view_range(period: Period, day: date | None, now: datetime) -> Range:
    """What Home shows: one day if there is one, or else the period"""
    return day_range(day) if day else period_range(period, now)
