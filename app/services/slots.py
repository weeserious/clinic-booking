from collections.abc import Iterable
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def slots_for_day(
    blocks: Iterable[tuple[time, time]],
    day: date,
    tz: ZoneInfo,
    slot: timedelta,
) -> list[datetime]:
    starts: list[datetime] = []
    for block_start, block_end in sorted(blocks):
        current = datetime.combine(day, block_start, tzinfo=tz)
        stop = datetime.combine(day, block_end, tzinfo=tz)
        while current + slot <= stop:
            starts.append(current)
            current += slot
    return starts


def within_hours(blocks: Iterable[tuple[time, time]], moment: datetime, slot: timedelta) -> bool:
    for block_start, block_end in blocks:
        start = datetime.combine(moment.date(), block_start, tzinfo=moment.tzinfo)
        end = datetime.combine(moment.date(), block_end, tzinfo=moment.tzinfo)
        if start <= moment and moment + slot <= end:
            return True
    return False
