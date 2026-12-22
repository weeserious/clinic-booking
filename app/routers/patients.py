from fastapi import APIRouter, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.deps import Booking, appointment_out
from app.errors import Conflict, documented
from app.models import Patient
from app.schemas import AppointmentOut, PatientCreate, PatientOut

router = APIRouter(prefix="/patients", tags=["patients"])


@router.post(
    "",
    response_model=PatientOut,
    status_code=status.HTTP_201_CREATED,
    summary="Register a patient",
    responses=documented("PATIENT_EXISTS"),
)
def create_patient(body: PatientCreate, service: Booking):
    db = service.db
    if db.scalars(select(Patient.id).where(Patient.phone == body.phone)).first():
        raise Conflict("A patient with that phone number already exists.", "PATIENT_EXISTS")
    patient = Patient(name=body.name, phone=body.phone, email=body.email)
    db.add(patient)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("A patient with that phone number already exists.", "PATIENT_EXISTS") from exc
    return patient


@router.get(
    "/{patient_id}", response_model=PatientOut, summary="Get a patient", responses=documented("PATIENT_NOT_FOUND")
)
def get_patient(patient_id: int, service: Booking):
    return service.get_patient(patient_id)


@router.get(
    "/{patient_id}/appointments",
    response_model=list[AppointmentOut],
    summary="Upcoming appointments",
    description="Booked appointments that have not started yet, earliest first.",
    responses=documented("PATIENT_NOT_FOUND"),
)
def upcoming_appointments(patient_id: int, service: Booking):
    return [appointment_out(a, service) for a in service.upcoming_for_patient(patient_id)]
