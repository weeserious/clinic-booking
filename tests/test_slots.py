from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.services.slots import slots_for_day, within_hours

TZ = ZoneInfo("Africa/Nairobi")
HALF_HOUR = timedelta(minutes=30)
DAY = date(2027, 1, 4)


def test_slots_cover_each_block_in_half_hours():
    slots = slots_for_day([(time(8, 0), time(10, 0))], DAY, TZ, HALF_HOUR)
    assert [s.time() for s in slots] == [time(8, 0), time(8, 30), time(9, 0), time(9, 30)]


def test_slot_that_would_run_past_closing_is_dropped():
    slots = slots_for_day([(time(9, 0), time(10, 15))], DAY, TZ, HALF_HOUR)
    assert [s.time() for s in slots] == [time(9, 0), time(9, 30)]


def test_lunch_break_between_blocks_has_no_slots():
    slots = slots_for_day([(time(13, 30), time(14, 30)), (time(8, 0), time(9, 0))], DAY, TZ, HALF_HOUR)
    assert [s.time() for s in slots] == [time(8, 0), time(8, 30), time(13, 30), time(14, 0)]


def test_no_blocks_means_no_slots():
    assert slots_for_day([], DAY, TZ, HALF_HOUR) == []


def test_within_hours_checks_whole_slot_fits():
    blocks = [(time(8, 0), time(12, 30))]
    assert within_hours(blocks, datetime(2027, 1, 4, 12, 0, tzinfo=TZ), HALF_HOUR)
    assert not within_hours(blocks, datetime(2027, 1, 4, 12, 15, tzinfo=TZ), HALF_HOUR)
    assert not within_hours(blocks, datetime(2027, 1, 4, 7, 30, tzinfo=TZ), HALF_HOUR)
