"""Times as the store sees them. Everything is stored in UTC; a day only makes sense where the store is."""

from datetime import datetime, timedelta, timezone

# Argentina has no daylight saving time, so a fixed offset is enough.
ARGENTINA = timezone(timedelta(hours=-3))


def argentina_time(moment: datetime) -> str:
    """The date and time in Argentina, in ISO format."""
    return moment.astimezone(ARGENTINA).isoformat()


def argentina_day(moment: datetime) -> str:
    """The calendar day in Argentina, in ISO format."""
    return moment.astimezone(ARGENTINA).date().isoformat()
