from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.models import Appointment
from app.schemas import AppointmentOut
from app.services.booking import BookingService


def system_clock() -> datetime:
    return datetime.now(UTC)


def get_clock() -> Callable[[], datetime]:
    return system_clock


def get_booking_service(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
) -> BookingService:
    return BookingService(db, settings, clock())


Booking = Annotated[BookingService, Depends(get_booking_service)]


def appointment_out(appointment: Appointment, service: BookingService) -> AppointmentOut:
    local = service.to_local
    return AppointmentOut(
        id=appointment.id,
        doctor_id=appointment.doctor_id,
        patient_id=appointment.patient_id,
        start_at=local(appointment.start_at),
        end_at=local(appointment.end_at),
        status=appointment.status,
        reason=appointment.reason,
        cancel_reason=appointment.cancel_reason,
        cancelled_at=local(appointment.cancelled_at) if appointment.cancelled_at else None,
        created_at=local(appointment.created_at),
        updated_at=local(appointment.updated_at),
    )
