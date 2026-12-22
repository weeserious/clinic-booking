from fastapi import APIRouter, status

from app.deps import Booking, appointment_out
from app.errors import documented
from app.schemas import AppointmentCreate, AppointmentOut, CancelRequest, RescheduleRequest

router = APIRouter(prefix="/appointments", tags=["appointments"])


@router.post(
    "",
    response_model=AppointmentOut,
    status_code=status.HTTP_201_CREATED,
    summary="Book a slot",
    description="Books a 30-minute slot. A time without an offset is read as clinic time (Africa/Nairobi).",
    responses=documented(
        "DOCTOR_NOT_FOUND",
        "PATIENT_NOT_FOUND",
        "SLOT_TAKEN",
        "PATIENT_BUSY",
        "SLOT_IN_PAST",
        "TOO_SOON",
        "OUTSIDE_WORKING_HOURS",
        "SLOT_NOT_ALIGNED",
    ),
)
def book(body: AppointmentCreate, service: Booking):
    appointment = service.book(body.doctor_id, body.patient_id, body.start_at, body.reason)
    return appointment_out(appointment, service)


@router.get(
    "/{appointment_id}",
    response_model=AppointmentOut,
    summary="Get an appointment",
    responses=documented("APPOINTMENT_NOT_FOUND"),
)
def get_appointment(appointment_id: int, service: Booking):
    return appointment_out(service.get_appointment(appointment_id), service)


@router.patch(
    "/{appointment_id}/cancel",
    response_model=AppointmentOut,
    summary="Cancel an appointment",
    description="Cancels with a reason. The slot becomes bookable again straight away.",
    responses=documented("APPOINTMENT_NOT_FOUND", "ALREADY_CANCELLED", "APPOINTMENT_STARTED"),
)
def cancel(appointment_id: int, body: CancelRequest, service: Booking):
    return appointment_out(service.cancel(appointment_id, body.reason), service)


@router.patch(
    "/{appointment_id}/reschedule",
    response_model=AppointmentOut,
    summary="Move an appointment",
    description="Moves the appointment to a new slot with the same doctor. The old slot is freed.",
    responses=documented(
        "APPOINTMENT_NOT_FOUND",
        "APPOINTMENT_CANCELLED",
        "APPOINTMENT_STARTED",
        "SLOT_TAKEN",
        "PATIENT_BUSY",
        "SLOT_IN_PAST",
        "TOO_SOON",
        "OUTSIDE_WORKING_HOURS",
        "SLOT_NOT_ALIGNED",
        "SAME_SLOT",
    ),
)
def reschedule(appointment_id: int, body: RescheduleRequest, service: Booking):
    return appointment_out(service.reschedule(appointment_id, body.start_at), service)
