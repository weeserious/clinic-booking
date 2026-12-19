import threading
from datetime import datetime

import pytest
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import Conflict
from app.models import Appointment
from app.services.booking import BookingService
from tests.conftest import NAIROBI, NOW


def test_database_rejects_second_active_booking_for_a_slot(app):
    start = datetime(2027, 1, 4, 9, tzinfo=NAIROBI)
    end = datetime(2027, 1, 4, 9, 30, tzinfo=NAIROBI)
    with Session(app.state.engine) as session:
        session.add(Appointment(doctor_id=1, patient_id=1, start_at=start, end_at=end))
        session.commit()
        session.add(Appointment(doctor_id=1, patient_id=2, start_at=start, end_at=end))
        with pytest.raises(IntegrityError):
            session.commit()


def test_cancelled_rows_do_not_block_the_slot(app):
    start = datetime(2027, 1, 4, 9, tzinfo=NAIROBI)
    end = datetime(2027, 1, 4, 9, 30, tzinfo=NAIROBI)
    with Session(app.state.engine) as session:
        session.add(Appointment(doctor_id=1, patient_id=1, start_at=start, end_at=end))
        session.commit()
        session.execute(update(Appointment).values(status="cancelled"))
        session.commit()
        session.add(Appointment(doctor_id=1, patient_id=2, start_at=start, end_at=end))
        session.commit()


def test_two_people_racing_for_one_slot(app, settings, monkeypatch):
    start = datetime(2027, 1, 4, 10, tzinfo=NAIROBI)
    barrier = threading.Barrier(2, timeout=10)
    original_check = BookingService._check_slot

    def check_then_wait(self, *args, **kwargs):
        original_check(self, *args, **kwargs)
        barrier.wait()

    monkeypatch.setattr(BookingService, "_check_slot", check_then_wait)
    results: list[str] = []

    def attempt(patient_id: int):
        with app.state.sessionmaker() as session:
            service = BookingService(session, settings, NOW)
            try:
                service.book(1, patient_id, start, None)
                results.append("booked")
            except Conflict as exc:
                results.append(exc.code)

    threads = [threading.Thread(target=attempt, args=(p,)) for p in (1, 2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert sorted(results) == ["SLOT_TAKEN", "booked"]
