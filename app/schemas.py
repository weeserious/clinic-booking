from datetime import date, datetime, time
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True)]


class WorkingHoursOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    weekday: int = Field(description="0 = Monday, 6 = Sunday")
    start_time: time
    end_time: time


class DoctorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    specialty: str
    working_hours: list[WorkingHoursOut]


class Slot(BaseModel):
    start_at: datetime
    end_at: datetime


class AvailabilityOut(BaseModel):
    doctor_id: int
    date: date
    timezone: str
    slot_minutes: int
    slots: list[Slot]


class PatientCreate(BaseModel):
    name: Annotated[Text, StringConstraints(min_length=2, max_length=120)]
    phone: Annotated[Text, StringConstraints(pattern=r"^\+?[0-9]{9,15}$")]
    email: EmailStr | None = None


class PatientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    phone: str
    email: str | None


class AppointmentCreate(BaseModel):
    doctor_id: int = Field(gt=0)
    patient_id: int = Field(gt=0)
    start_at: datetime = Field(
        description="Slot start. A time without an offset is read as clinic time.",
        examples=["2027-01-04T09:00:00+03:00"],
    )
    reason: Annotated[Text, StringConstraints(max_length=255)] | None = None


class CancelRequest(BaseModel):
    reason: Annotated[Text, StringConstraints(min_length=3, max_length=500)]


class RescheduleRequest(BaseModel):
    start_at: datetime = Field(examples=["2027-01-04T10:30:00+03:00"])


class AppointmentOut(BaseModel):
    id: int
    doctor_id: int
    patient_id: int
    start_at: datetime
    end_at: datetime
    status: str
    reason: str | None
    cancel_reason: str | None
    cancelled_at: datetime | None
    created_at: datetime
    updated_at: datetime
