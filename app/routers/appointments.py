from fastapi import APIRouter, status

from app.deps import Booking, appointment_out
from app.schemas import AppointmentCreate, AppointmentOut, CancelRequest, RescheduleRequest

router = APIRouter(prefix="/appointments", tags=["appointments"])


@router.post("", response_model=AppointmentOut, status_code=status.HTTP_201_CREATED)
def book(body: AppointmentCreate, service: Booking):
    appointment = service.book(body.doctor_id, body.patient_id, body.start_at, body.reason)
    return appointment_out(appointment, service)


@router.get("/{appointment_id}", response_model=AppointmentOut)
def get_appointment(appointment_id: int, service: Booking):
    return appointment_out(service.get_appointment(appointment_id), service)


@router.patch("/{appointment_id}/cancel", response_model=AppointmentOut)
def cancel(appointment_id: int, body: CancelRequest, service: Booking):
    return appointment_out(service.cancel(appointment_id, body.reason), service)


@router.patch("/{appointment_id}/reschedule", response_model=AppointmentOut)
def reschedule(appointment_id: int, body: RescheduleRequest, service: Booking):
    return appointment_out(service.reschedule(appointment_id, body.start_at), service)
