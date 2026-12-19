from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import Conflict, InvalidSlot, NotFound
from app.models import Appointment, AppointmentStatus, Doctor, Patient
from app.services.slots import slots_for_day, within_hours


class BookingService:
    def __init__(self, db: Session, settings: Settings, now: datetime):
        self.db = db
        self.settings = settings
        self.tz = settings.tz
        self.slot = timedelta(minutes=settings.slot_minutes)
        self.lead = timedelta(minutes=settings.min_lead_minutes)
        self.now = now.astimezone(UTC)

    def get_doctor(self, doctor_id: int) -> Doctor:
        doctor = self.db.get(Doctor, doctor_id)
        if doctor is None:
            raise NotFound(f"Doctor {doctor_id} does not exist.", "DOCTOR_NOT_FOUND")
        return doctor

    def get_patient(self, patient_id: int) -> Patient:
        patient = self.db.get(Patient, patient_id)
        if patient is None:
            raise NotFound(f"Patient {patient_id} does not exist.", "PATIENT_NOT_FOUND")
        return patient

    def get_appointment(self, appointment_id: int, lock: bool = False) -> Appointment:
        query = select(Appointment).where(Appointment.id == appointment_id)
        if lock:
            query = query.with_for_update()
        appointment = self.db.scalars(query).first()
        if appointment is None:
            raise NotFound(f"Appointment {appointment_id} does not exist.", "APPOINTMENT_NOT_FOUND")
        return appointment

    def to_local(self, moment: datetime) -> datetime:
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=self.tz)
        return moment.astimezone(self.tz)

    def _blocks(self, doctor: Doctor, day: date):
        return [(h.start_time, h.end_time) for h in doctor.working_hours if h.weekday == day.weekday()]

    def available_slots(self, doctor_id: int, day: date) -> list[datetime]:
        doctor = self.get_doctor(doctor_id)
        candidates = slots_for_day(self._blocks(doctor, day), day, self.tz, self.slot)
        if not candidates:
            return []
        day_start = datetime.combine(day, datetime.min.time(), tzinfo=self.tz)
        taken = self.db.scalars(
            select(Appointment.start_at).where(
                Appointment.doctor_id == doctor_id,
                Appointment.status == AppointmentStatus.BOOKED.value,
                Appointment.start_at >= day_start,
                Appointment.start_at < day_start + timedelta(days=1),
            )
        ).all()
        taken_utc = {t.astimezone(UTC) for t in taken}
        earliest = self.now + self.lead
        return [s for s in candidates if s >= earliest and s.astimezone(UTC) not in taken_utc]

    def _check_slot(self, doctor: Doctor, patient_id: int, start: datetime, skip_id: int | None = None) -> None:
        if start < self.now:
            raise InvalidSlot("That time is in the past.", "SLOT_IN_PAST")
        if start < self.now + self.lead:
            raise InvalidSlot(
                f"Appointments must be booked at least {self.settings.min_lead_minutes} minutes ahead.",
                "TOO_SOON",
            )
        blocks = self._blocks(doctor, start.date())
        if not within_hours(blocks, start, self.slot):
            raise InvalidSlot(f"{doctor.name} is not working at that time.", "OUTSIDE_WORKING_HOURS")
        if start not in slots_for_day(blocks, start.date(), self.tz, self.slot):
            raise InvalidSlot(
                f"Appointments start on {self.settings.slot_minutes}-minute slots, for example 09:00 or 09:30.",
                "SLOT_NOT_ALIGNED",
            )
        end = start + self.slot
        overlapping = (
            select(Appointment.id)
            .where(
                Appointment.status == AppointmentStatus.BOOKED.value,
                Appointment.start_at < end,
                Appointment.end_at > start,
            )
            .limit(1)
        )
        if skip_id is not None:
            overlapping = overlapping.where(Appointment.id != skip_id)
        if self.db.scalars(overlapping.where(Appointment.doctor_id == doctor.id)).first():
            raise Conflict("That slot is already booked.", "SLOT_TAKEN")
        if self.db.scalars(overlapping.where(Appointment.patient_id == patient_id)).first():
            raise Conflict("The patient already has another appointment at that time.", "PATIENT_BUSY")

    def _commit(self) -> None:
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise Conflict("That slot was just booked by someone else.", "SLOT_TAKEN") from exc

    def book(self, doctor_id: int, patient_id: int, start_at: datetime, reason: str | None) -> Appointment:
        doctor = self.get_doctor(doctor_id)
        self.get_patient(patient_id)
        start = self.to_local(start_at)
        self._check_slot(doctor, patient_id, start)
        appointment = Appointment(
            doctor_id=doctor.id,
            patient_id=patient_id,
            start_at=start,
            end_at=start + self.slot,
            status=AppointmentStatus.BOOKED.value,
            reason=reason,
        )
        self.db.add(appointment)
        self._commit()
        return appointment

    def _ensure_not_started(self, appointment: Appointment, action: str) -> None:
        if appointment.start_at <= self.now:
            raise Conflict(f"This appointment has already started, so it cannot be {action}.", "APPOINTMENT_STARTED")

    def cancel(self, appointment_id: int, reason: str) -> Appointment:
        appointment = self.get_appointment(appointment_id, lock=True)
        if appointment.is_cancelled:
            raise Conflict("This appointment is already cancelled.", "ALREADY_CANCELLED")
        self._ensure_not_started(appointment, "cancelled")
        appointment.status = AppointmentStatus.CANCELLED.value
        appointment.cancel_reason = reason
        appointment.cancelled_at = self.now
        self._commit()
        return appointment

    def reschedule(self, appointment_id: int, start_at: datetime) -> Appointment:
        appointment = self.get_appointment(appointment_id, lock=True)
        if appointment.is_cancelled:
            raise Conflict(
                "A cancelled appointment cannot be rescheduled. Book a new one instead.",
                "APPOINTMENT_CANCELLED",
            )
        self._ensure_not_started(appointment, "rescheduled")
        start = self.to_local(start_at)
        if start == appointment.start_at:
            raise InvalidSlot("The appointment is already at that time.", "SAME_SLOT")
        doctor = self.get_doctor(appointment.doctor_id)
        self._check_slot(doctor, appointment.patient_id, start, skip_id=appointment.id)
        appointment.start_at = start
        appointment.end_at = start + self.slot
        self._commit()
        return appointment

    def upcoming_for_patient(self, patient_id: int) -> list[Appointment]:
        self.get_patient(patient_id)
        return list(
            self.db.scalars(
                select(Appointment)
                .where(
                    Appointment.patient_id == patient_id,
                    Appointment.status == AppointmentStatus.BOOKED.value,
                    Appointment.start_at >= self.now,
                )
                .order_by(Appointment.start_at, Appointment.id)
            )
        )
