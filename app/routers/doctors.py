from datetime import date

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.deps import Booking
from app.models import Doctor
from app.schemas import AvailabilityOut, DoctorOut, Slot

router = APIRouter(prefix="/doctors", tags=["doctors"])


@router.get("", response_model=list[DoctorOut])
def list_doctors(service: Booking):
    return service.db.scalars(select(Doctor).order_by(Doctor.id)).all()


@router.get("/{doctor_id}", response_model=DoctorOut)
def get_doctor(doctor_id: int, service: Booking):
    return service.get_doctor(doctor_id)


@router.get("/{doctor_id}/availability", response_model=AvailabilityOut)
def availability(
    doctor_id: int,
    service: Booking,
    day: date = Query(alias="date", description="Day in clinic time, YYYY-MM-DD"),
):
    starts = service.available_slots(doctor_id, day)
    return AvailabilityOut(
        doctor_id=doctor_id,
        date=day,
        timezone=service.settings.timezone,
        slot_minutes=service.settings.slot_minutes,
        slots=[Slot(start_at=s, end_at=s + service.slot) for s in starts],
    )
